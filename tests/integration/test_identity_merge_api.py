"""M3 identity API records human decisions without merging Person rows."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.provenance_log import verify_chain
from genealogy_pro.storage.repositories import PersonRepository

STAMP = datetime(2026, 11, 18, tzinfo=UTC)
SIGNALS = {
    "parents": 1.0,
    "name": 1.0,
    "birth_year": 1.0,
    "birth_place": 1.0,
    "spouse": 1.0,
    "residence": 1.0,
}


def seed_people(path: Path) -> tuple[str, str]:
    first, second = new_id(IdPrefix.PERSON), new_id(IdPrefix.PERSON)
    with connect(path) as conn:
        repository = PersonRepository(conn)
        repository.create(
            Person(id=first, normalized_name="nunez, aurora", given_name="Aurora", surname="Núñez"),
            at=STAMP,
        )
        repository.create(
            Person(
                id=second, normalized_name="nunez, aurora", given_name="Aurora", surname="Núñez"
            ),
            at=STAMP,
        )
    return first, second


def test_identity_candidate_is_visible_and_confirmation_never_merges(tmp_path: Path) -> None:
    db = tmp_path / "identity.db"
    init_database(db)
    person_a, person_b = seed_people(db)
    client = TestClient(create_app(db))

    created = client.post(
        "/api/identity/merge-candidates",
        json={
            "person_a_id": person_a,
            "person_b_id": person_b,
            "provider_id": "openarchieven",
            "source_reference": "https://example.test/record/42",
            "signals": SIGNALS,
            "reason": "all six observed comparisons agree with the source record",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["candidate"]["score"] == 100
    assert body["candidate"]["band"] == "merge_candidate"
    assert body["person_a"]["label"] == "Aurora Núñez"
    assert body["person_b"]["label"] == "Aurora Núñez"

    queued = client.get("/api/identity/merge-candidates/queue").json()
    assert [item["candidate"]["id"] for item in queued] == [body["candidate"]["id"]]
    filtered = client.get(
        "/api/identity/merge-candidates/queue", params={"person": person_a}
    ).json()
    assert [item["candidate"]["id"] for item in filtered] == [body["candidate"]["id"]]
    entry = client.get(f"/api/identity/merge-candidates/queue/{body['candidate']['id']}")
    assert entry.status_code == 200

    decision = client.post(
        f"/api/identity/merge-candidates/{body['candidate']['id']}/confirm",
        json={"note": "the cited source confirms the match"},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["outcome"] == "confirmed"
    assert decision.json()["people_merged"] is False
    duplicate_decision = client.post(
        f"/api/identity/merge-candidates/{body['candidate']['id']}/confirm",
        json={"note": "second decision is refused"},
    )
    assert duplicate_decision.status_code == 409
    assert client.get("/api/identity/merge-candidates/queue").json() == []

    with connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM person").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM identity_merge_candidate").fetchone()[0] == 1
        assert verify_chain(conn).ok


def test_api_rejection_records_reason_without_merging(tmp_path: Path) -> None:
    db = tmp_path / "identity.db"
    init_database(db)
    person_a, person_b = seed_people(db)
    client = TestClient(create_app(db))
    created = client.post(
        "/api/identity/merge-candidates",
        json={
            "person_a_id": person_a,
            "person_b_id": person_b,
            "provider_id": "openarchieven",
            "source_reference": "openarchieven:record-42",
            "signals": SIGNALS,
            "reason": "the archival record raised a candidate",
        },
    )
    candidate_id = created.json()["candidate"]["id"]
    response = client.post(
        f"/api/identity/merge-candidates/{candidate_id}/reject",
        json={"note": "different birth year"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "rejected"
    assert response.json()["people_merged"] is False
    with connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM person").fetchone()[0] == 2
        row = conn.execute(
            "SELECT status, decision_note FROM identity_merge_candidate WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        assert tuple(row) == ("rejected", "different birth year")
        assert verify_chain(conn).ok


def test_missing_identity_candidate_is_a_404(tmp_path: Path) -> None:
    db = tmp_path / "identity.db"
    init_database(db)
    client = TestClient(create_app(db))
    response = client.get(
        "/api/identity/merge-candidates/queue/CND-00000000-0000-0000-0000-000000000000"
    )
    assert response.status_code == 404


def test_candidate_whose_person_was_removed_is_a_409(tmp_path: Path) -> None:
    db = tmp_path / "identity.db"
    init_database(db)
    person_a, person_b = seed_people(db)
    client = TestClient(create_app(db))
    created = client.post(
        "/api/identity/merge-candidates",
        json={
            "person_a_id": person_a,
            "person_b_id": person_b,
            "provider_id": "openarchieven",
            "source_reference": "openarchieven:record-42",
            "signals": SIGNALS,
            "reason": "the archival record raised a candidate",
        },
    )
    assert created.status_code == 201, created.text
    candidate_id = created.json()["candidate"]["id"]

    removed = client.delete(f"/api/tree/authoring/persons/{person_b}")
    assert removed.status_code == 200

    entry = client.get(f"/api/identity/merge-candidates/queue/{candidate_id}")
    assert entry.status_code == 409
    assert "missing person" in entry.json()["detail"]


def test_low_score_and_empty_reason_are_refused(tmp_path: Path) -> None:
    db = tmp_path / "identity.db"
    init_database(db)
    person_a, person_b = seed_people(db)
    client = TestClient(create_app(db))

    low = client.post(
        "/api/identity/merge-candidates",
        json={
            "person_a_id": person_a,
            "person_b_id": person_b,
            "provider_id": "openarchieven",
            "source_reference": "openarchieven:record-42",
            "signals": {"name": 1.0},
            "reason": "only the name is observed",
        },
    )
    assert low.status_code == 422
    assert "below the 70-point" in low.json()["detail"]

    body = client.post(
        "/api/identity/merge-candidates",
        json={
            "person_a_id": person_a,
            "person_b_id": person_b,
            "provider_id": "openarchieven",
            "source_reference": "openarchieven:record-42",
            "signals": SIGNALS,
            "reason": "source-backed comparison",
        },
    ).json()
    invalid = client.post(
        f"/api/identity/merge-candidates/{body['candidate']['id']}/reject",
        json={"note": " "},
    )
    assert invalid.status_code == 422
