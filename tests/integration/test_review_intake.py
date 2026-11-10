"""From a validated extraction to a pending queue entry (Task 1.12; SPEC §6 rules 1 and 2).

Task 1.11 proved the extractor cannot cite a thing it was not given. Task 1.12 proved the queue
cannot be left by a machine. This file tests the corridor between them, where those two guarantees
either connect or quietly break: extraction output that reaches the database without passing
through `proposed_evidence` defeats the one-way door at a step nobody thought to guard.

The extractions here are built by hand rather than produced by LM Studio. That is deliberate: the
corridor's rules are deterministic, and whether a lineage suggestion is dropped does not depend on
which model wrote the page.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.ai.extraction import (
    EXTRACTION_PROMPT_HASH,
    ExtractedDate,
    ExtractedPerson,
    ExtractedPlace,
    ExtractedRecord,
    ExtractedRelationship,
)
from genealogy_pro.capture.evidence import DEFAULT_EVIDENCE_TYPE
from genealogy_pro.domain.entities import ProposedEvidence
from genealogy_pro.domain.enums import ActorKind, ClaimStatus, ClaimType, ProposalStatus
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.packs.loader import load_pack
from genealogy_pro.review.intake import RECORD_EVENT_TYPES, IntakeContext, proposals_from_extraction
from genealogy_pro.review.queue import NotAcceptableError, accept, queue
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import ProposalRepository
from tests.integration.test_review_queue import World  # the fixture, not a second copy of it

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
LATER = datetime(2026, 10, 31, 10, 30, tzinfo=UTC)
BAPTISM = "parish_baptism"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    yield conn
    conn.close()


def baptism_extraction() -> ExtractedRecord:
    """What the validator would hand over for a Cambados baptism page."""
    return ExtractedRecord(
        persons=(ExtractedPerson(name="Aurora Núñez", quote="bautizada: Aurora Núñez"),),
        places=(ExtractedPlace(name="Cambados", quote="de esta parroquia de Cambados"),),
        dates=(ExtractedDate(value="3 de enero de 1884", quote="nació el 3 de enero de 1884"),),
        relationships=(
            ExtractedRelationship(
                kind="parent",
                parent="Jacinto Núñez",
                child="Aurora Núñez",
                quote="hija de Jacinto Núñez",
            ),
        ),
        witnesses=(ExtractedPerson(name="Manuel Otero", quote="testigo: Manuel Otero"),),
        occupations=(ExtractedPerson(name="labradora", quote="oficio: labradora"),),
    )


def run_corridor(
    world: World,
    record: ExtractedRecord,
    *,
    record_type: str = BAPTISM,
    store: bool = True,
):
    """The corridor, and — when `store` — the recording a model's actor is allowed to do."""
    report = proposals_from_extraction(
        record,
        IntakeContext(
            source_id=world.source_id,
            subject_person_id=world.person_id,
            record_type=record_type,
            model_id="qwen2.5-7b",
            prompt_hash=EXTRACTION_PROMPT_HASH,
            confidence=88,
            page_number=21,
        ),
    )
    if store:
        repository = ProposalRepository(world.conn, actor=ActorKind.AI_SUGGESTION)
        for proposal in report.proposals:
            repository.record(proposal, at=STAMP)
    return report


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_a_validated_extraction_lands_only_in_the_queue(db: sqlite3.Connection) -> None:
    """The corridor's whole purpose: extraction output touches exactly one table."""
    world = World(db).build()
    report = run_corridor(world, baptism_extraction())

    assert len(report.proposals) == 3  # the date, the place, the occupation
    assert count(db, "proposed_evidence") == 3
    assert count(db, "claim") == 0
    assert count(db, "claim_role") == 0
    assert count(db, "evidence") == 0
    assert count(db, "event") == 0
    assert all(p.status == ProposalStatus.PENDING for p in report.proposals)
    assert len(queue(db)) == 3


def test_a_proposal_keeps_the_source_page_and_prompt_it_came_from(db: sqlite3.Connection) -> None:
    """A reviewer has to be able to check a claim against the thing the model was shown."""
    world = World(db).build()
    birth = run_corridor(world, baptism_extraction()).proposals[0]

    assert birth.source_id == world.source_id
    assert birth.subject_person_id == world.person_id
    assert birth.model_id == "qwen2.5-7b"
    assert birth.prompt_hash == EXTRACTION_PROMPT_HASH
    assert birth.page_number == 21
    assert birth.confidence == 88
    assert birth.claim_type == ClaimType.BIRTH.value
    assert birth.value == "3 de enero de 1884"
    assert birth.event_date == "3 de enero de 1884"
    assert birth.extracted_text == "nació el 3 de enero de 1884"


def test_lineage_suggestions_never_reach_the_queue(db: sqlite3.Connection) -> None:
    """SPEC §4 rule 3: lineage enters through role edges and merges, never through a queue."""
    world = World(db).build()
    report = run_corridor(world, baptism_extraction(), store=False)

    assert not any(p.claim_type == ClaimType.PARENT_CHILD.value for p in report.proposals)
    assert any("lineage suggestion" in reason for reason in report.skipped)
    assert len(report.skipped) == 3  # relationships, bare names, witnesses


def test_the_corridor_and_the_door_refuse_lineage_the_same_way(db: sqlite3.Connection) -> None:
    """The door is still there: a lineage proposal cannot become a claim."""
    world = World(db).build()
    smuggled = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=world.source_id,
        subject_person_id=world.person_id,
        claim_type=ClaimType.PARENT_CHILD.value,
        extracted_text="hija de Jacinto Núñez",
        model_id="qwen2.5-7b",
        prompt_hash=EXTRACTION_PROMPT_HASH,
        value="Jacinto Núñez",
    )
    ProposalRepository(db, actor=ActorKind.AI_SUGGESTION).record(smuggled, at=STAMP)

    with pytest.raises(NotAcceptableError, match="cannot be accepted as a fact"):
        accept(db, smuggled.id, note="the page clearly says so", at=LATER)
    assert count(db, "claim") == 0
    assert count(db, "evidence") == 0


def test_a_date_with_no_record_type_is_not_a_claim(db: sqlite3.Connection) -> None:
    """A bare date means nothing until somebody says which event it dates."""
    world = World(db).build()
    report = run_corridor(world, baptism_extraction(), record_type="census_return", store=False)

    assert not any(p.claim_type == ClaimType.BIRTH.value for p in report.proposals)
    assert any("no event to belong to" in reason for reason in report.skipped)
    assert len(report.proposals) == 2  # occupation and residence name their own event


def test_an_empty_extraction_produces_nothing_and_says_nothing(db: sqlite3.Connection) -> None:
    """An empty answer is a valid answer (the prompt says so), not a silent failure."""
    world = World(db).build()
    empty = ExtractedRecord(
        persons=(), places=(), dates=(), relationships=(), witnesses=(), occupations=()
    )
    report = run_corridor(world, empty, store=False)

    assert report.proposals == ()
    assert report.skipped == ()


def test_the_corridor_refuses_a_proposal_with_no_source(db: sqlite3.Connection) -> None:
    """An orphaned suggestion could never become evidence, so it never enters the queue."""
    with pytest.raises(ValueError, match="empty source"):
        proposals_from_extraction(
            baptism_extraction(),
            IntakeContext(
                source_id="",
                subject_person_id=new_id(IdPrefix.PERSON),
                record_type=BAPTISM,
                model_id="qwen2.5-7b",
                prompt_hash=EXTRACTION_PROMPT_HASH,
            ),
        )


def test_the_corridor_refuses_a_proposal_about_nobody(db: sqlite3.Connection) -> None:
    """A claim has to be about somebody; a blank subject is the same hole as a blank source."""
    with pytest.raises(ValueError, match="about somebody"):
        proposals_from_extraction(
            baptism_extraction(),
            IntakeContext(
                source_id=new_id(IdPrefix.SOURCE),
                subject_person_id="   ",
                record_type=BAPTISM,
                model_id="qwen2.5-7b",
                prompt_hash=EXTRACTION_PROMPT_HASH,
            ),
        )


def test_every_declared_record_type_maps_to_a_judgeable_claim() -> None:
    """The corridor's record map and the door's claim table describe the same facts.

    Both lists are curated by hand. If one gains a lineage or identity type while the other does
    not, the corridor would queue a suggestion that `accept` can only refuse — a queue full of
    buttons that always fail.
    """
    for record_type, claim_type in RECORD_EVENT_TYPES.items():
        assert claim_type in DEFAULT_EVIDENCE_TYPE, f"{record_type} maps to {claim_type}"


def test_the_corridor_queues_only_record_types_a_shipped_pack_declares() -> None:
    """The queue's record map is a subset of what the packs actually say exists.

    A pack that drops `parish_baptism` while the corridor still queues it would propose
    suggestions whose record kind no region claims — the drift SPEC §7's "adding a country
    is adding a pack, never a code change" is meant to prevent.
    """
    packs_root = Path(__file__).resolve().parents[2] / "packs"
    declared = {
        record.id
        for sub in ("es-ES/galicia", "ar")
        for record in load_pack(packs_root / sub).record_types
    }
    assert set(RECORD_EVENT_TYPES) <= declared, sorted(set(RECORD_EVENT_TYPES) - declared)


def test_accepting_an_intake_proposal_reaches_the_scored_tree(db: sqlite3.Connection) -> None:
    """The full corridor: extraction, queue, human decision, claim — in that order."""
    world = World(db).build()
    birth = run_corridor(world, baptism_extraction()).proposals[0]

    decision = accept(db, birth.id, note="checked the folio against the index", at=LATER)
    assert decision.claim_id is not None and decision.evidence_id is not None

    claim = db.execute(
        "SELECT status, value, event_date FROM claim WHERE id = ?", (decision.claim_id,)
    ).fetchone()
    assert claim["status"] == ClaimStatus.HYPOTHESIS.value
    assert claim["value"] == "3 de enero de 1884"
    assert claim["event_date"] == "3 de enero de 1884"
    assert count(db, "evidence") == 1
    assert count(db, "proposed_evidence") == 3
