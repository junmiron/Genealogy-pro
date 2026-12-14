"""Accepting an arrival row reaches the scored tree -- and deciding one row decides one row.

The arrival corridor ends where every suggestion ends: a human accepts it, and only then does a
claim exist. Two things are pinned here: the accepted row becomes a scored migration claim, and
two rows that both match the person stay independent decisions -- they are two voyages, not one
ambiguity group, so accepting one must not withdraw the other.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.domain.enums import ActorKind, ProposalStatus
from genealogy_pro.review.arrivals import (
    ArrivalContext,
    ArrivalReport,
    parse_arrivals,
    plan_arrivals,
)
from genealogy_pro.review.queue import accept, queue
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository, ProposalRepository
from tests.integration.test_review_queue import World

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
HEADER = "Apellido\tNombre\tEdad\tBarco\tFecha de Arribo\tDestino"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    yield conn
    conn.close()


def queued(world: World, *lines: str) -> ArrivalReport:
    parsed = parse_arrivals("\n".join((HEADER, *lines)) + "\n")
    person = PersonRepository(world.conn).get(world.person_id)
    assert person is not None
    report = plan_arrivals(
        parsed.rows,
        person=person,
        context=ArrivalContext(source_id=world.source_id, subject_person_id=world.person_id),
    )
    repository = ProposalRepository(world.conn, actor=ActorKind.AI_SUGGESTION)
    for proposal in report.proposals:
        repository.record(proposal, at=STAMP)
    return report


def test_accepting_an_arrival_reaches_the_scored_tree(db: sqlite3.Connection) -> None:
    world = World(db).build()
    report = queued(world, "NUÑEZ\tAURORA\t30\tCONTE GRANDE\t1950/05/28\tBuenos Aires")

    decision = accept(
        db,
        report.proposals[0].id,
        note="the row is her, and the ship and date are legible",
        at=STAMP,
    )

    assert decision.claim_id is not None
    row = db.execute(
        "SELECT claim_type, status, score, band FROM claim WHERE id = ?", (decision.claim_id,)
    ).fetchone()
    assert row is not None
    assert row["claim_type"] == "migration"
    assert row["score"] is not None
    assert row["band"] is not None


def test_accepting_one_uncertain_row_leaves_the_other_pending(db: sqlite3.Connection) -> None:
    world = World(db).build()
    report = queued(
        world,
        "NUÑEZ\tAURORA\t30\tCONTE GRANDE\t1950/05/28\tBuenos Aires",
        "NUÑEZ\tAURORA\t31\tCONTE GRANDE\t1951/01/02\tBuenos Aires",
    )
    first, second = report.proposals
    assert first.match_status == second.match_status == "uncertain"
    assert first.match_group_id is None and second.match_group_id is None

    accept(db, first.id, note="the first voyage is hers", at=STAMP)

    stored = ProposalRepository(db).get(second.id)
    assert stored is not None
    assert stored.status == ProposalStatus.PENDING
    assert [entry.proposal.id for entry in queue(db)] == [second.id]
