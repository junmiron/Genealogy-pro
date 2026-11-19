"""M3 identity review is provenance-backed and never changes Person rows."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Person, Provider
from genealogy_pro.domain.enums import ProviderKind
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.identity.candidate import (
    CandidateBelowThresholdError,
    CandidateNotFoundError,
    CandidateNotPendingError,
    IdentitySuggestion,
    MergeCandidateStatus,
)
from genealogy_pro.identity.queue import MergeCandidateRepository
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.provenance_log import verify_chain
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProviderRepository,
)

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
SIGNALS = {
    "name": 1.0,
    "birth_year": 1.0,
    "birth_place": 1.0,
    "parents": 1.0,
    "spouse": 1.0,
    "residence": 1.0,
}


def fresh_database(tmp_path: Path) -> Path:
    path = tmp_path / "genealogy.db"
    init_database(path)
    return path


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(fresh_database(tmp_path))
    yield conn
    conn.close()


class World:
    """Two live people and one free-provider reference for candidate tests."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.person_a = new_id(IdPrefix.PERSON)
        self.person_b = new_id(IdPrefix.PERSON)
        self.provider = new_id(IdPrefix.PROVIDER)

    def build(self) -> World:
        people = PersonRepository(self.conn)
        people.create(
            Person(
                id=self.person_a,
                normalized_name="nunez, aurora",
                given_name="Aurora",
                surname="Núñez",
            ),
            at=STAMP,
        )
        people.create(
            Person(
                id=self.person_b,
                normalized_name="nunez, aurora",
                given_name="Aurora",
                surname="Núñez",
            ),
            at=STAMP,
        )
        ProviderRepository(self.conn).create(
            Provider(
                id=self.provider, name="Open Archives", kind=ProviderKind.RECORDS, country="NL"
            ),
            at=STAMP,
        )
        return self

    def enqueue(self, *, signals: dict[str, float] = SIGNALS):
        return MergeCandidateRepository(self.conn).enqueue(
            IdentitySuggestion(
                person_a_id=self.person_a,
                person_b_id=self.person_b,
                provider_id="openarchieven",
                source_reference="openarchieven:record-42",
                signals=signals,
                reason="archive result and matching name/year signals",
            ),
            at=STAMP,
        )


@pytest.fixture
def world(db: sqlite3.Connection) -> World:
    return World(db).build()


def test_enqueue_persists_source_reference_score_and_signals(
    db: sqlite3.Connection, world: World
) -> None:
    candidate = world.enqueue()
    stored = MergeCandidateRepository(db).get(candidate.id)
    assert stored.status is MergeCandidateStatus.PENDING
    assert stored.score == 100
    assert stored.signals == SIGNALS
    assert stored.reason == "archive result and matching name/year signals"
    assert stored.provider_id == "openarchieven"
    assert stored.source_reference == "openarchieven:record-42"
    assert verify_chain(db).ok


def test_score_below_manual_review_is_not_queued(world: World) -> None:
    with pytest.raises(CandidateBelowThresholdError, match="below the 70-point"):
        world.enqueue(signals={"name": 1.0})


def test_pending_queue_filters_by_person(world: World) -> None:
    candidate = world.enqueue()
    repository = MergeCandidateRepository(world.conn)
    assert [item.id for item in repository.pending()] == [candidate.id]
    assert [item.id for item in repository.pending(person_id=world.person_b)] == [candidate.id]
    assert repository.pending(person_id=new_id(IdPrefix.PERSON)) == ()


def test_human_confirmation_is_not_a_person_merge(db: sqlite3.Connection, world: World) -> None:
    candidate = world.enqueue()
    repository = MergeCandidateRepository(db)
    confirmed = repository.confirm(candidate.id, note="both records identify Aurora", at=STAMP)

    assert confirmed.status is MergeCandidateStatus.CONFIRMED
    assert repository.pending() == ()
    assert PersonRepository(db).get(world.person_a) is not None
    assert PersonRepository(db).get(world.person_b) is not None
    assert world.person_a != world.person_b
    assert db.execute("SELECT count(*) FROM person").fetchone()[0] == 2
    assert verify_chain(db).ok


def test_rejection_keeps_people_separate_and_records_reason(
    db: sqlite3.Connection, world: World
) -> None:
    candidate = world.enqueue()
    repository = MergeCandidateRepository(db)
    rejected = repository.reject(candidate.id, note="the year conflicts", at=STAMP)

    assert rejected.status is MergeCandidateStatus.REJECTED
    assert rejected.decision_note == "the year conflicts"
    assert db.execute("SELECT count(*) FROM person").fetchone()[0] == 2
    assert verify_chain(db).ok


def test_a_decided_candidate_cannot_be_decided_again(world: World) -> None:
    candidate = world.enqueue()
    repository = MergeCandidateRepository(world.conn)
    repository.reject(candidate.id, note="not a match", at=STAMP)
    with pytest.raises(CandidateNotPendingError, match="already rejected"):
        repository.confirm(candidate.id, note="changed my mind", at=STAMP)


def test_missing_candidate_is_not_found(world: World) -> None:
    with pytest.raises(CandidateNotFoundError, match="no merge candidate"):
        MergeCandidateRepository(world.conn).get("CND-00000000-0000-0000-0000-000000000000")


def test_empty_decision_note_is_refused(world: World) -> None:
    candidate = world.enqueue()
    with pytest.raises(ValueError, match="needs a reason"):
        MergeCandidateRepository(world.conn).confirm(candidate.id, note=" ", at=STAMP)
