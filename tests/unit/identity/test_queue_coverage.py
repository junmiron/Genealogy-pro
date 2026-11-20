"""Additional coverage for identity/queue.py guard clauses (SPEC §11 floor)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from genealogy_pro.domain.entities import Person, Provider
from genealogy_pro.domain.enums import ProviderKind
from genealogy_pro.identity.candidate import IdentitySuggestion
from genealogy_pro.identity.queue import MergeCandidateRepository
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository, ProviderRepository

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
SIGNALS = {
    "name": 1.0,
    "birth_year": 1.0,
    "birth_place": 1.0,
    "parents": 1.0,
    "spouse": 1.0,
    "residence": 1.0,
}


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.db"
    init_database(path)
    conn = connect(path)
    person_repo = PersonRepository(conn)
    provider_repo = ProviderRepository(conn)
    person_repo.create(Person(id="PER-00000001", normalized_name="Alice"))
    person_repo.create(Person(id="PER-00000002", normalized_name="Bob"))
    provider_repo.create(Provider(id="strata", kind=ProviderKind.MANUAL, name="Strata"))
    conn.commit()
    yield conn
    conn.close()


def _suggestion():
    return IdentitySuggestion(
        person_a_id="PER-00000001",
        person_b_id="PER-00000002",
        provider_id="strata",
        source_reference="SRC-00000001",
        signals=SIGNALS,
        reason="same name",
    )


def test_enqueue_rejects_unknown_person(db):
    repo = MergeCandidateRepository(db)
    suggestion = IdentitySuggestion(
        person_a_id="PER-99999999",
        person_b_id="PER-00000002",
        provider_id="strata",
        source_reference="SRC-00000001",
        signals=SIGNALS,
        reason="same name",
    )
    with pytest.raises(Exception):  # noqa: B017
        repo.enqueue(suggestion, at=STAMP)


def test_decide_rejects_empty_note(db):
    repo = MergeCandidateRepository(db)
    candidate = repo.enqueue(_suggestion(), at=STAMP)
    with pytest.raises(ValueError, match="needs a reason"):
        repo.confirm(candidate.id, note="   ", at=STAMP)


def test_enqueue_rejects_in_transaction(db):
    repo = MergeCandidateRepository(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(Exception):  # noqa: B017
            repo.enqueue(_suggestion(), at=STAMP)
    finally:
        db.execute("ROLLBACK")


def test_enqueue_rollback_on_duplicate_id(db, monkeypatch):
    repo = MergeCandidateRepository(db)
    c1 = repo.enqueue(_suggestion(), at=STAMP)
    import genealogy_pro.identity.queue as q  # noqa: PLC0415

    monkeypatch.setattr(q, "new_id", lambda prefix: c1.id)
    with pytest.raises(Exception):  # noqa: B017
        repo.enqueue(_suggestion(), at=STAMP)


def test_get_rejects_invalid_stored_signals(db):
    # Insert a candidate with bad signals directly
    db.execute(
        "INSERT INTO identity_merge_candidate (id, person_a_id, person_b_id, provider_id, "
        "source_reference, score, signals_json, reason, status, created_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?)",
        (
            "MC-BAD",
            "PER-00000001",
            "PER-00000002",
            "strata",
            "SRC-1",
            80,
            '{"bad": "signal"}',
            "reason",
            "pending",
            "2026-01-01T00:00:00",
        ),
    )
    db.commit()
    repo = MergeCandidateRepository(db)
    with pytest.raises(Exception):  # noqa: B017
        repo.get("MC-BAD")


def test_require_updated_rejects_stale(db):
    from genealogy_pro.identity.queue import _require_updated  # noqa: PLC0415

    with pytest.raises(Exception):  # noqa: B017
        _require_updated("MC-00000001", 0)


def test_decide_rejects_in_transaction(db):
    repo = MergeCandidateRepository(db)
    candidate = repo.enqueue(_suggestion(), at=STAMP)
    db.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(Exception):  # noqa: B017
            repo.confirm(candidate.id, note="ok", at=STAMP)
    finally:
        db.execute("ROLLBACK")
