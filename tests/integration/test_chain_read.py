"""One conclusion's chain, read out of a real database (Task 1.14; SPEC §1 story 5, §13, §14).

The pure builder is tested on its own; this file is about the legs only rows can prove: that the
repository reference and the record date reach the chain, that a scan and its transcription travel
together, that both sides of a disagreement arrive with the extract that asserted them, and -- the
part ADR-019 exists for -- that a witness retired last week empties the verdict even when the claim
row still says `PROVEN`.

Nothing here writes a verdict. The chain reads, the gate decides.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.domain.entities import (
    Claim,
    Contradiction,
    ContradictionSide,
    Evidence,
    MediaObject,
    Person,
    Source,
)
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConflictSeverity,
    EvidenceType,
    LineageRole,
    ScoreComponent,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.domain.scoring import ComponentScore, ComponentScores
from genealogy_pro.evidence.chain import ProvenanceChain
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.provenance_log import (
    GENESIS,
    link_problems,
    tip_hash,
    verify_chain,
)
from genealogy_pro.storage.repositories import (
    ClaimRepository,
    ContradictionRepository,
    EvidenceRepository,
    MediaLinkRepository,
    MediaRepository,
    PersonRepository,
    SourceRepository,
)

MOMENT = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
SCAN = "0" * 64
REPOSITORY = "Archivo Diocesano de Santiago"
#: 30 + 25 + 20 + 10.5 + 10 = 95.5, which `round_half_up` settles at 96: proven, with a minor
#: conflict still costing part of the consistency axis (SPEC §5).
TOTAL = 96


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "chain.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


@dataclass(frozen=True, slots=True)
class Conclusion:
    """One parentage with every leg of SPEC §1 story 5 attached to it."""

    claim_id: str
    child: str
    parent: str
    sources: tuple[str, ...]
    extracts: tuple[str, ...]
    media_id: str
    segments: tuple[str, ...]


def _person(conn: sqlite3.Connection, name: str) -> str:
    person_id = new_id(IdPrefix.PERSON)
    PersonRepository(conn).create(Person(id=person_id, normalized_name=name), reason="fixture")
    return person_id


def _provider(conn: sqlite3.Connection, name: str) -> str:
    provider_id = new_id(IdPrefix.PROVIDER)
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        (provider_id, name, "records", MOMENT.isoformat()),
    )
    return provider_id


def _record(conn: sqlite3.Connection, provider_id: str, title: str, tier: SourceTier) -> str:
    """A source that can be cited, dated and visited (SPEC §1 story 5's repository leg)."""
    source_id = new_id(IdPrefix.SOURCE)
    SourceRepository(conn).create(
        Source(
            id=source_id,
            provider_id=provider_id,
            title=title,
            citation=f"{title}, folio 12, entry 84",
            retrieved_at=MOMENT,
            tier=tier,
            created_or_published="1884",
            repository_reference=REPOSITORY,
        ),
        reason="fixture",
    )
    return source_id


def _extract(
    conn: sqlite3.Connection, source_id: str, text: str, segments: tuple[str, ...] = ()
) -> str:
    evidence_id = new_id(IdPrefix.EVIDENCE)
    EvidenceRepository(conn).create(
        Evidence(
            id=evidence_id,
            source_id=source_id,
            evidence_type=EvidenceType.PARENT_RELATIONSHIP,
            extracted_text=text,
            created_at=MOMENT,
            confidence=95,
            transcript_segment_ids=segments,
        ),
        reason="fixture",
    )
    return evidence_id


def _page(conn: sqlite3.Connection, claim_id: str, segments: tuple[str, ...]) -> str:
    """A scan attached to the conclusion, with its transcription written on it."""
    media_id = new_id(IdPrefix.MEDIA)
    MediaRepository(conn).create(
        MediaObject(
            id=media_id,
            mime_type="image/png",
            path="scans/register-folio-12.png",
            url="https://archive.example.org/register/12.png",
            sha256=SCAN,
            captured_at=MOMENT,
        ),
        reason="scan attached",
    )
    MediaLinkRepository(conn).ensure(media_id, claim_id=claim_id, role="scan of the register page")
    conn.executemany(
        "INSERT INTO transcript_segment (id, media_id, text, confidence, model_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [
            (segment_id, media_id, text, confidence, "kraken-lite", MOMENT.isoformat())
            for segment_id, text, confidence in (
                (segments[0], "Aurora, fillo de Jacinto Outeiro", 97),
                (segments[1], "[illegible line]", 41),
            )
        ],
    )
    return media_id


def build_conclusion(conn: sqlite3.Connection) -> Conclusion:
    """Two primary records, one scan, one minor conflict, the arithmetic stored."""
    provider = _provider(conn, "Diocesan Archive")
    register = _record(conn, provider, "Parish register of Santiago", SourceTier.PRIMARY)
    civil = _record(conn, provider, "Civil index, A Coruña", SourceTier.SECONDARY)
    child = _person(conn, "Outeiro, Aurora")
    parent = _person(conn, "Outeiro, Jacinto")
    segments = (new_id(IdPrefix.TRANSCRIPT), new_id(IdPrefix.TRANSCRIPT))
    extracts = (
        _extract(conn, register, "Aurora, fillo de Jacinto Outeiro", segments),
        _extract(conn, civil, "Aurora Outeiro, nacida el 3 de enero de 1884", segments),
    )

    claim_id = new_id(IdPrefix.CLAIM)
    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.HYPOTHESIS,
            event_date="1884-01-03",
        ),
        extracts,
        reason="fixture",
    )
    conn.executemany(
        "INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)",
        [(claim_id, child, str(LineageRole.CHILD)), (claim_id, parent, str(LineageRole.FATHER))],
    )

    media_id = _page(conn, claim_id, segments)

    ContradictionRepository(conn).record(
        Contradiction(
            id=new_id(IdPrefix.CONTRADICTION),
            subject_kind="claim",
            subject_id=claim_id,
            field_name="birth_year",
            explanation="the register names no year; the civil index states 1884",
            sides=(
                ContradictionSide(side=1, assertion="born 1884", evidence_id=extracts[1]),
                ContradictionSide(side=2, assertion="year not stated", evidence_id=extracts[0]),
            ),
            severity=ConflictSeverity.MINOR,
        ),
        reason="fixture",
    )

    ClaimRepository(conn).set_score(
        claim_id,
        ComponentScores(
            policy_version=1,
            total=TOTAL,
            components=(
                ComponentScore(ScoreComponent.SOURCE_QUALITY, 1.0, 30),
                ComponentScore(ScoreComponent.INDEPENDENCE, 1.0, 25),
                ComponentScore(ScoreComponent.CORROBORATION, 1.0, 20),
                ComponentScore(ScoreComponent.CONSISTENCY, 0.7, 15),
                ComponentScore(ScoreComponent.EVENT_PROXIMITY, 1.0, 10),
            ),
        ),
    )
    # Proven only because the gate says so, and only after the arithmetic was stored: the trail
    # then carries the decision, which is what SPEC §1 story 5's "reasoning path" is.
    ClaimRepository(conn).change_status(
        claim_id, ClaimStatus.PROVEN, reason="every gate condition met"
    )
    return Conclusion(claim_id, child, parent, (register, civil), extracts, media_id, segments)


def chain_of(db: sqlite3.Connection) -> tuple[ProvenanceChain, Conclusion]:
    """The fixture, then the chain read back from it: a live conclusion always has a chain."""
    fixture = build_conclusion(db)
    chain = load_chain(db, fixture.claim_id)
    assert chain is not None
    return chain, fixture


# ------------------------------------------------------------------ the legs


def test_the_witness_leg_names_the_document_the_issue_the_repository_and_the_original(
    db: sqlite3.Connection,
) -> None:
    chain, fixture = chain_of(db)

    assert chain.claim_id == fixture.claim_id
    assert chain.claim_type is ClaimType.PARENT_CHILD
    assert chain.subject_person_id == fixture.child
    assert len(chain.witnesses) == 2
    assert {witness.source_id for witness in chain.witnesses} == set(fixture.sources)
    first = chain.witnesses[0]
    assert first.source_title == "Parish register of Santiago"
    assert first.citation == "Parish register of Santiago, folio 12, entry 84"
    assert first.record_date == "1884"
    assert first.repository_reference == REPOSITORY
    assert first.provider_name == "Diocesan Archive"
    # No derivation recorded: the register is its own root original (SPEC §5).
    assert first.root_original_ids == (fixture.sources[0],)
    assert chain.source_count() == 2


def test_the_scan_and_its_transcription_are_part_of_the_chain(db: sqlite3.Connection) -> None:
    chain, fixture = chain_of(db)

    assert len(chain.media) == 1
    page = chain.media[0]
    assert page.media_id == fixture.media_id
    assert page.role == "scan of the register page"
    assert page.locator == "scans/register-folio-12.png"
    assert page.sha256 == SCAN
    assert page.is_local is True
    assert [segment.confidence for segment in page.segments] == [97, 41]
    assert set(page.evidence_ids) == set(fixture.extracts)


def test_the_confidence_calculation_shows_each_axis_with_the_weight_that_was_used(
    db: sqlite3.Connection,
) -> None:
    chain, _ = chain_of(db)

    assert chain.score == TOTAL
    assert chain.policy_version == 1
    assert len(chain.calculation) == 5
    quality = next(
        item for item in chain.calculation if item.component is ScoreComponent.SOURCE_QUALITY
    )
    assert (quality.value, quality.weight) == (1.0, 30)


def test_a_conclusion_that_meets_every_gate_condition_is_called_proven_and_reports_no_gap(
    db: sqlite3.Connection,
) -> None:
    chain, _ = chain_of(db)

    assert chain.proven is True
    assert chain.verdict == "proven"
    assert chain.failed_conditions == ()
    assert chain.gaps == ()


# ------------------------------------------------------------------ the verdict, recomputed


def test_a_retired_witness_empties_the_verdict_even_when_the_claim_row_says_proven(
    db: sqlite3.Connection,
) -> None:
    """ADR-019: status records a decision, the chain reports what stands now."""
    _, fixture = chain_of(db)
    claims = ClaimRepository(db)
    claims.remove_support(
        fixture.claim_id, fixture.extracts[1], reason="the index proved to be a copy"
    )
    EvidenceRepository(db).tombstone(fixture.extracts[1], reason="the extract was a duplicate")

    chain = load_chain(db, fixture.claim_id)

    assert chain is not None
    assert chain.status is ClaimStatus.PROVEN  # the decision a researcher made, preserved
    assert chain.proven is False
    assert chain.verdict == "not proven"
    assert any("needs at least 2" in condition for condition in chain.failed_conditions)
    assert len(chain.witnesses) == 1


def test_a_missing_leg_is_named_beside_the_verdict_rather_than_inside_it(
    db: sqlite3.Connection,
) -> None:
    """ADR-020: absence is a fact about the data, not a second verdict."""
    _, fixture = chain_of(db)
    # `media_object` is retired by tombstoning, not deletion (SPEC §12), and the chain reads only
    # live rows. There is no repository write for this because Task 1.14 is a read surface.
    db.execute(
        "UPDATE media_object SET tombstoned_at = ? WHERE id = ?",
        (MOMENT.isoformat(), fixture.media_id),
    )

    chain = load_chain(db, fixture.claim_id)

    assert chain is not None
    assert chain.proven is True  # SPEC §5's gate did not change, and the chain does not override it
    assert chain.media == ()
    assert "no scan, photograph or pdf attached to this conclusion" in chain.gaps


def test_a_source_that_names_no_repository_is_reported_as_a_gap_not_as_proof(
    db: sqlite3.Connection,
) -> None:
    _, fixture = chain_of(db)
    db.execute("UPDATE source SET repository_reference = NULL WHERE id = ?", (fixture.sources[0],))

    chain = load_chain(db, fixture.claim_id)

    assert chain is not None
    assert chain.gaps == ("1 of 2 sources name no repository",)
    assert chain.proven is True


# ------------------------------------------------------------------ conflicts and the trail


def test_both_sides_of_a_disagreement_arrive_with_their_severity_and_status(
    db: sqlite3.Connection,
) -> None:
    chain, _ = chain_of(db)

    assert len(chain.conflicts) == 1
    conflict = chain.conflicts[0]
    assert conflict.severity is ConflictSeverity.MINOR
    assert conflict.field_name == "birth_year"
    assert sorted(side.assertion for side in conflict.sides) == ["born 1884", "year not stated"]
    assert conflict.resolution is None
    assert chain.open_conflicts() == chain.conflicts


def test_the_reasoning_path_is_the_audit_log_in_the_order_it_was_written(
    db: sqlite3.Connection,
) -> None:
    chain, fixture = chain_of(db)

    actions = [event.action for event in chain.trail]
    assert actions[0] == "created"
    assert "status_changed" in actions
    # The trail covers the conclusion, the extracts behind it and the disagreements about it --
    # not the provider's own bookkeeping (SPEC §1 story 5's reasoning path, not an audit dump).
    entities = {event.entity_id for event in chain.trail}
    assert fixture.claim_id in entities
    assert set(fixture.extracts) <= entities
    assert {conflict.id for conflict in chain.conflicts} <= entities
    assert chain.integrity == ()


def test_a_grafted_audit_entry_is_reported_as_a_broken_link(db: sqlite3.Connection) -> None:
    """The log is append-only, so the honest test is that a graft is detected, not prevented."""
    _, fixture = chain_of(db)
    db.execute(
        "INSERT INTO provenance_log (id, at, actor_kind, action, entity_id, reason,"
        " before_hash, after_hash, before_json, after_json, prev_link)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            new_id(IdPrefix.PROVENANCE_EVENT),
            MOMENT.isoformat(),
            "user",
            "updated",
            fixture.claim_id,
            "grafted entry",
            None,
            None,
            None,
            None,
            GENESIS,
        ),
    )

    chain = load_chain(db, fixture.claim_id)

    assert chain is not None
    assert any("does not link to the one before it" in problem for problem in chain.integrity)
    # An integrity warning never rewrites the proof verdict: it is reported beside it.
    assert chain.proven is True


def test_an_unproven_conclusion_states_which_gate_conditions_failed(
    db: sqlite3.Connection,
) -> None:
    """SPEC §14 acceptance 4: "not proven" is never a bare word."""
    provider = _provider(db, "Family tree site")
    source_id = _record(db, provider, "Ancestors tree export", SourceTier.USER_GENERATED_TREE)
    child = _person(db, "Seoane, Rosa")
    claim_id = new_id(IdPrefix.CLAIM)

    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.HYPOTHESIS,
        ),
        [_extract(db, source_id, "Rosa Seoane, daughter of an unnamed mother")],
        reason="imported from a tree",
    )

    chain = load_chain(db, claim_id)

    assert chain is not None
    assert chain.proven is False
    assert chain.verdict.startswith("not proven")
    assert "no score has ever been recorded" in chain.verdict
    assert len(chain.failed_conditions) >= 2
    assert any("authority-backed" in condition for condition in chain.failed_conditions)
    # The legs this chain does not have are named too, beside the gate's own answer.
    assert "no scan, photograph or pdf attached to this conclusion" in chain.gaps
    assert any("no confidence calculation" in gap for gap in chain.gaps)


def test_a_withdrawn_conclusion_still_answers_with_its_chain(db: sqlite3.Connection) -> None:
    _, fixture = chain_of(db)
    ClaimRepository(db).change_status(
        fixture.claim_id, ClaimStatus.REJECTED, reason="decided against on review"
    )

    chain = load_chain(db, fixture.claim_id)

    assert chain is not None
    assert chain.verdict == "withdrawn -- decided against, and kept on the record"
    assert chain.proven is False
    assert len(chain.witnesses) == 2  # SPEC §12: a rejected conclusion is never erased


# ------------------------------------------------------------------ absence, budget, shape


def test_a_conclusion_that_does_not_exist_has_no_chain(db: sqlite3.Connection) -> None:
    assert load_chain(db, "CLM-00000000-0000-7000-8000-000000000000") is None


def test_a_retired_conclusion_is_not_read_as_a_chain(db: sqlite3.Connection) -> None:
    _, fixture = chain_of(db)
    ClaimRepository(db).tombstone(fixture.claim_id, reason="merged into another record")

    # SPEC §6 rule 4: nothing live may depend on a retired record.
    assert load_chain(db, fixture.claim_id) is None
    assert load_chain(db, fixture.claim_id) is None


def test_no_leg_of_a_chain_is_rendered_as_a_percentage(db: sqlite3.Connection) -> None:
    chain, _ = chain_of(db)

    assert "%" not in str(chain)
    assert chain.score == TOTAL  # points out of the pack's own 100, not a probability of truth


def test_a_wide_chain_stays_inside_the_read_budget(db: sqlite3.Connection) -> None:  # SPEC §13
    provider = _provider(db, "Diocesan Archive")
    sources = tuple(
        _record(db, provider, f"Register volume {index}", SourceTier.PRIMARY) for index in range(40)
    )
    child = _person(db, "Outeiro, Aurora")
    claim_id = new_id(IdPrefix.CLAIM)

    ClaimRepository(db).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=child,
            status=ClaimStatus.HYPOTHESIS,
        ),
        [_extract(db, source, f"entry {index}") for index, source in enumerate(sources)],
        reason="many witnesses",
    )

    started = time.perf_counter()
    chain = load_chain(db, claim_id)
    elapsed = (time.perf_counter() - started) * 1000

    assert chain is not None
    assert len(chain.witnesses) == 40
    assert elapsed < 200


def test_the_first_entry_of_a_chain_is_checked_against_genesis(tmp_path: Path) -> None:
    """A trail starting at seq 1 must start at genesis, or the history is shorter than it claims."""
    fresh = tmp_path / "fresh.db"
    init_database(fresh)
    conn = connect(fresh)

    # Rows placed without an audit entry, so the claim's own `created` event is the log's first
    # entry: entry 1 has nothing before it, and its link must be GENESIS.
    person_id = new_id(IdPrefix.PERSON)
    provider_id = new_id(IdPrefix.PROVIDER)
    source_id = new_id(IdPrefix.SOURCE)
    evidence_id = new_id(IdPrefix.EVIDENCE)
    claim_id = new_id(IdPrefix.CLAIM)
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        (person_id, "outeiro, aurora", MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        (provider_id, "Diocesan Archive", "records", MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source_id, provider_id, "Register", "folio 1", MOMENT.isoformat(), 1, MOMENT.isoformat()),
    )
    conn.execute(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at)"
        " VALUES (?, ?, 'parent_relationship', 'Aurora, fillo de Jacinto', ?)",
        (evidence_id, source_id, MOMENT.isoformat()),
    )

    ClaimRepository(conn).create(
        Claim(
            id=claim_id,
            claim_type=ClaimType.PARENT_CHILD,
            subject_person_id=person_id,
            status=ClaimStatus.HYPOTHESIS,
        ),
        [evidence_id],
        reason="the first thing ever recorded",
    )

    chain = load_chain(conn, claim_id)
    assert chain is not None
    assert len(chain.trail) == 1
    assert chain.integrity == ()
    conn.close()


def test_an_empty_scope_reads_no_audit_entries_rather_than_the_whole_log(
    db: sqlite3.Connection,
) -> None:
    assert link_problems(db, ()) == ()
    assert link_problems(db, ("CLM-00000000-0000-7000-8000-000000000000",)) == ()


def test_an_audit_entry_using_a_word_the_vocabulary_does_not_know_is_refused(
    db: sqlite3.Connection,
) -> None:
    chain, fixture = chain_of(db)
    assert chain.trail

    # The log refuses UPDATE and DELETE, so a bad verb can only arrive by append: the chain read
    # still refuses to guess what "teleported" means (SPEC §4, no invented values).
    db.execute(
        "INSERT INTO provenance_log (id, at, actor_kind, action, entity_id, reason, prev_link)"
        " VALUES (?, ?, 'user', 'teleported', ?, 'invented verb', ?)",
        ("evt-verb", MOMENT.isoformat(), fixture.claim_id, tip_hash(db)),
    )
    db.commit()

    with pytest.raises(ValueError, match="not in the actor or action vocabulary"):
        load_chain(db, fixture.claim_id)


def test_a_log_with_a_missing_entry_reports_the_cut_rather_than_the_gap(
    db: sqlite3.Connection,
) -> None:
    """A trail whose predecessor row is absent is a cut, not a leg the chain lacks."""
    chain, fixture = chain_of(db)
    assert chain.integrity == ()

    last_seq = db.execute("SELECT MAX(seq) FROM provenance_log").fetchone()[0]
    # An entry written at seq last_seq+2 while seq last_seq+1 never existed: the history has a hole
    # in it, which is exactly what a restore that dropped a row would leave behind.
    db.execute(
        "INSERT INTO provenance_log (seq, id, at, actor_kind, action, entity_id, reason, prev_link)"
        " VALUES (?, ?, ?, 'user', 'updated', ?, 'written over a hole', ?)",
        (last_seq + 2, "evt-hole", MOMENT.isoformat(), fixture.claim_id, tip_hash(db)),
    )
    db.commit()

    problems = link_problems(db, (fixture.claim_id,))
    assert problems == (f"entry {last_seq + 2}: the entry before it is not in the log",)
    assert verify_chain(db).problems  # the whole-log sweep agrees there is a break
