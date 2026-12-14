"""The review-queue API: the same door, seen from the browser side (Task 1.12).

These tests are not about JSON shape. They check that the HTTP layer reaches the *same* one-way
door the CLI does: it can list what is pending and hand a decision to `review.queue`, and it has no
route of its own to a conclusion. An endpoint that scored, filtered or wrote a claim by itself
would pass a shape test and fail SPEC §6 rule 1, so every assertion here ends in the database —
read through a second connection, the way a separate process would read it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.domain.entities import Person, ProposedEvidence, Provider, Source
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    ProposalStatus,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
)

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
TEXT = "nació el 3 de enero de 1884"
CITATION = "Acta de bautismo 3-1-1884, parroquia de Cambados"
MISSING = "PRS-00000000-0000-0000-0000-000000000000"
ABSENT_PERSON = "PER-00000000-0000-0000-0000-000000000000"


def audit(conn: sqlite3.Connection, entity_id: str) -> list[tuple[str, str]]:
    """Who touched this row, in chain order: the same check the queue tests make."""
    rows = conn.execute(
        "SELECT actor_kind, action FROM provenance_log WHERE entity_id = ? ORDER BY seq",
        (entity_id,),
    ).fetchall()
    return [(str(row["actor_kind"]), str(row["action"])) for row in rows]


def live_rows(conn: sqlite3.Connection, table: str) -> list[sqlite3.Row]:
    return conn.execute(f"SELECT * FROM {table} WHERE tombstoned_at IS NULL").fetchall()


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


class World:
    """One person, one citable source, and the file they both live in."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.person_id = new_id(IdPrefix.PERSON)
        self.provider_id = new_id(IdPrefix.PROVIDER)
        self.source_id = new_id(IdPrefix.SOURCE)

    def connection(self) -> closing[sqlite3.Connection]:
        return closing(connect(self.path))

    def build(self) -> World:
        with self.connection() as conn:
            PersonRepository(conn).create(
                Person(
                    id=self.person_id,
                    normalized_name="nunez, aurora",
                    given_name="Aurora",
                    surname="Núñez",
                ),
                at=STAMP,
            )
            ProviderRepository(conn).create(
                Provider(
                    id=self.provider_id,
                    name="Parroquia de Cambados",
                    kind=ProviderKind.RECORDS,
                    country="ES",
                ),
                at=STAMP,
            )
            SourceRepository(conn).create(
                Source(
                    id=self.source_id,
                    provider_id=self.provider_id,
                    title="Acta de bautismo, Cambados, 1884",
                    citation=CITATION,
                    retrieved_at=STAMP,
                    tier=SourceTier.PRIMARY,
                ),
                at=STAMP,
            )
        return self

    def suggestion(self, *, claim_type: ClaimType = ClaimType.BIRTH) -> ProposedEvidence:
        """One pending machine suggestion, recorded under the model actor."""
        proposal = ProposedEvidence(
            id=new_id(IdPrefix.PROPOSAL),
            source_id=self.source_id,
            subject_person_id=self.person_id,
            claim_type=claim_type.value,
            extracted_text=TEXT,
            model_id="qwen2.5-7b",
            prompt_hash="0" * 64,
            value="3 January 1884",
            event_date="1884-01-03",
            confidence=91,
            page_number=21,
            created_at=STAMP,
        )
        with self.connection() as conn:
            ProposalRepository(conn, actor=ActorKind.AI_SUGGESTION).record(proposal, at=STAMP)
        return proposal


@pytest.fixture
def world(tmp_path: Path) -> tuple[World, TestClient]:
    """A seeded database and the app built over it, in that order."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    return World(path).build(), TestClient(create_app(path))


def test_health_reports_the_database_it_is_open_on(tmp_path: Path) -> None:
    path = tmp_path / "quiet.db"
    body = TestClient(create_app(path)).get("/api/health").json()
    assert body["status"] == "ok"
    assert str(path) in body["database"]


def test_the_queue_lists_a_pending_suggestion_with_its_context(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()

    entries = client.get("/api/review/queue").json()
    assert len(entries) == 1
    entry = entries[0]
    assert entry["proposal"]["id"] == proposal.id
    assert entry["proposal"]["status"] == "pending"
    assert entry["proposal"]["extracted_text"] == TEXT
    assert entry["proposal"]["page_number"] == 21
    assert entry["person"]["label"] == "Aurora Núñez"
    assert entry["source"]["citation"] == CITATION
    assert entry["source"]["tier"] == "primary"


def test_the_queue_can_be_filtered_to_one_person(world: tuple[World, TestClient]) -> None:
    ctx, client = world
    ctx.suggestion()

    mine = client.get("/api/review/queue", params={"person": ctx.person_id}).json()
    assert len(mine) == 1
    assert client.get("/api/review/queue", params={"person": ABSENT_PERSON}).json() == []


def test_an_empty_queue_is_an_empty_list_not_an_error(world: tuple[World, TestClient]) -> None:
    _ctx, client = world
    response = client.get("/api/review/queue")
    assert response.status_code == 200
    assert response.json() == []


def test_accepting_through_the_api_writes_evidence_and_a_draft_claim(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()

    response = client.post(
        f"/api/review/{proposal.id}/accept",
        json={"note": "read the scan myself"},
    )
    assert response.status_code == 200
    decision = response.json()
    assert decision["outcome"] == "accepted"
    assert decision["evidence_id"]
    assert decision["claim_id"]

    with ctx.connection() as check:
        stored = ProposalRepository(check).get(proposal.id)
        assert stored is not None and stored.status == ProposalStatus.ACCEPTED
        assert len(live_rows(check, "evidence")) == 1
        assert live_rows(check, "claim")[0]["status"] == ClaimStatus.HYPOTHESIS.value

        # SPEC §6 rule 1's whole point: the decision came from a person, and the log says so.
        assert audit(check, proposal.id) == [("ai_suggestion", "created"), ("user", "updated")]


def test_accepting_through_the_api_can_carry_a_correction(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()
    client.post(
        f"/api/review/{proposal.id}/accept",
        json={"note": "the date is a transcription slip", "event_date": "1884-01-05"},
    )
    with ctx.connection() as check:
        claim = live_rows(check, "claim")[0]
        assert claim["event_date"] == "1884-01-05"
        assert claim["value"] == "3 January 1884"
        # The model's own words stay untouched, correction or not: the reviewer's change is
        # recorded as a decision, not as a rewrite of what the page said.
        assert live_rows(check, "evidence")[0]["extracted_text"] == TEXT


def test_rejecting_through_the_api_leaves_no_evidence_and_no_claim(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()
    response = client.post(
        f"/api/review/{proposal.id}/reject",
        json={"note": "that page is a different person"},
    )
    assert response.status_code == 200
    assert response.json()["outcome"] == "rejected"

    with ctx.connection() as check:
        assert live_rows(check, "evidence") == []
        assert live_rows(check, "claim") == []
        stored = ProposalRepository(check).get(proposal.id)
        assert stored is not None and stored.status == ProposalStatus.REJECTED
        # A refused suggestion never reaches what the gate and the scorer read.
        assert count(check, "claim_score_component") == 0
        assert count(check, "contradiction") == 0
        assert audit(check, proposal.id) == [("ai_suggestion", "created"), ("user", "updated")]


def test_a_blank_reason_is_a_422_before_any_row_is_written(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()
    refused = client.post(f"/api/review/{proposal.id}/accept", json={"note": ""})
    assert refused.status_code == 422
    with ctx.connection() as check:
        stored = ProposalRepository(check).get(proposal.id)
        assert stored is not None and stored.status == ProposalStatus.PENDING
        assert audit(check, proposal.id) == [("ai_suggestion", "created")]


def test_a_missing_id_is_a_404_and_a_decided_one_is_a_409(world: tuple[World, TestClient]) -> None:
    ctx, client = world
    proposal = ctx.suggestion()

    assert client.get(f"/api/review/queue/{MISSING}").status_code == 404

    client.post(f"/api/review/{proposal.id}/accept", json={"note": "confirmed by hand"})
    second = client.post(f"/api/review/{proposal.id}/accept", json={"note": "again"})
    assert second.status_code == 409
    assert second.json()["error"] == "AlreadyDecidedError"
    with ctx.connection() as check:
        # The second attempt wrote nothing: a decision is asked of a person once.
        assert count(check, "evidence") == 1
        assert audit(check, proposal.id) == [("ai_suggestion", "created"), ("user", "updated")]


def test_a_lineage_suggestion_cannot_be_accepted_as_a_fact(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion(claim_type=ClaimType.PARENT_CHILD)
    response = client.post(
        f"/api/review/{proposal.id}/accept",
        json={"note": "looks right to me"},
    )
    assert response.status_code == 422
    assert "lineage and identity claims" in response.json()["message"]
    with ctx.connection() as check:
        assert live_rows(check, "claim") == []


def test_a_decided_entry_is_still_readable_from_the_queue(
    world: tuple[World, TestClient],
) -> None:
    ctx, client = world
    proposal = ctx.suggestion()
    client.post(f"/api/review/{proposal.id}/reject", json={"note": "wrong page"})

    entry = client.get(f"/api/review/queue/{proposal.id}").json()
    assert entry["proposal"]["status"] == "rejected"
    assert entry["proposal"]["decision_note"] == "wrong page"
    assert client.get("/api/review/queue").json() == []


def test_the_queue_shows_why_an_arrival_row_is_uncertain(
    world: tuple[World, TestClient],
) -> None:
    """An uncertain suggestion carries its match status and reason to the screen."""
    ctx, client = world
    proposal = ctx.suggestion(claim_type=ClaimType.MIGRATION)
    with ctx.connection() as conn:
        conn.execute(
            "UPDATE proposed_evidence SET match_status = ?, match_reason = ? WHERE id = ?",
            ("uncertain", "name similarity 0.70 below the match threshold", proposal.id),
        )
        conn.commit()

    entry = client.get("/api/review/queue").json()[0]

    assert entry["proposal"]["match_status"] == "uncertain"
    assert entry["proposal"]["match_reason"] == ("name similarity 0.70 below the match threshold")
