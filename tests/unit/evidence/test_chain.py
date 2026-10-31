"""The chain's verdict, tested without a database (Task 1.14; SPEC §1 story 5, §14 acceptance 4).

SPEC §1 story 5 asks for a chain and one sentence: *not proven* when a link is missing. That
sentence is the part most likely to drift, because three surfaces -- CLI, API, browser -- would each
write their own if it were not in one place. These tests pin the wording itself, with no database,
no policy pack and no clock, so a change to the phrasing fails immediately and cannot be argued
about at the level of a JSON diff.

The tests also hold the line ADR-020 draws: a missing leg is named as a gap *beside* the verdict,
never smuggled into it. The gate is SPEC §5's, and it is the only thing that decides proven.
"""

from __future__ import annotations

from datetime import UTC, datetime

from genealogy_pro.domain.entities import Contradiction, ContradictionSide, ProvenanceEvent
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    ConflictSeverity,
    EvidenceType,
    ProvenanceAction,
    ProviderKind,
    ScoreComponent,
    SourceTier,
)
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.domain.scoring import ComponentScore
from genealogy_pro.evidence.chain import (
    ChainClaim,
    ChainLegs,
    ChainMedia,
    ChainSegment,
    build_chain,
)

MOMENT = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)


def witness(
    evidence_id: str,
    source_id: str,
    *,
    repository: str | None = "Archivo de la Catedral de Santiago",
    segments: tuple[str, ...] = (),
) -> SupportedBy:
    """One extract and the document behind it, shaped like the traversal returns it."""
    return SupportedBy(
        claim_id="CLM-1",
        evidence_id=evidence_id,
        evidence_type=EvidenceType.PARENT_RELATIONSHIP,
        extracted_text='"Aurora, fillo de Jacinto"',
        confidence=92,
        transcript_segment_ids=segments,
        source_id=source_id,
        source_title="Parish register, Santiago",
        citation="Parish register, folio 12, entry 84",
        record_date="1884-01-03",
        repository_reference=repository,
        retrieved_at="2026-10-29",
        tier=SourceTier.PRIMARY,
        provider_id="PVD-1",
        provider_name="Diocesan Archive",
        provider_kind=ProviderKind.RECORDS,
        root_original_ids=(source_id,),
        quality=None,
        analysis_note="quoted directly from the register entry",
    )


def claim(
    *,
    status: ClaimStatus = ClaimStatus.PROVEN,
    band: ConfidenceBand | None = ConfidenceBand.PROVEN,
    score: int | None = 97,
) -> ChainClaim:
    return ChainClaim(
        claim_id="CLM-1",
        claim_type=ClaimType.PARENT_CHILD,
        subject_person_id="PER-1",
        status=status,
        band=band,
        score=score,
        policy_version=1,
    )


def arithmetic() -> tuple[ComponentScore, ...]:
    return tuple(
        ComponentScore(component, 1.0, weight)
        for component, weight in (
            (ScoreComponent.SOURCE_QUALITY, 30),
            (ScoreComponent.INDEPENDENCE, 25),
            (ScoreComponent.CORROBORATION, 20),
            (ScoreComponent.CONSISTENCY, 15),
            (ScoreComponent.EVENT_PROXIMITY, 10),
        )
    )


def step(sequence: int, action: ProvenanceAction, reason: str) -> ProvenanceEvent:
    return ProvenanceEvent(
        id=f"PRV-{sequence}",
        at=MOMENT,
        actor_kind=ActorKind.USER,
        action=action,
        entity_id="CLM-1",
        reason=reason,
    )


def conflict() -> Contradiction:
    return Contradiction(
        id="CTR-1",
        subject_kind="claim",
        subject_id="CLM-1",
        field_name="birth_year",
        explanation="the register says 1884, the civil record says 1885",
        sides=(
            ContradictionSide(side=1, assertion="born 1884", evidence_id="EVD-1"),
            ContradictionSide(side=2, assertion="born 1885", evidence_id="EVD-2"),
        ),
        severity=ConflictSeverity.MINOR,
    )


# ------------------------------------------------------------------ the verdict


def test_a_chain_that_passes_every_gate_condition_is_called_proven() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1", segments=("SEG-1",)), witness("EVD-2", "SRC-2")),
        ChainLegs(
            media=(
                ChainMedia(
                    media_id="MED-1",
                    role="scan of the register page",
                    locator="notes/register-12.png",
                    mime_type="image/png",
                    sha256="0" * 64,
                    segments=(
                        ChainSegment("SEG-1", "Aurora, fillo de Jacinto", 97, "kraken-lite"),
                    ),
                ),
            ),
            calculation=arithmetic(),
            trail=(step(1, ProvenanceAction.CREATED, "imported"),),
        ),
    )

    assert chain.proven is True
    assert chain.verdict == "proven"
    assert chain.failed_conditions == ()
    assert chain.gaps == ()


def test_a_failed_gate_names_every_condition_that_failed_in_the_gate_s_own_order() -> None:
    failures = (
        "band is highly_likely, needs proven",
        "1 supporting source(s), needs at least 2",
        "1 unresolved major conflict(s); 0 minor one(s) do not block proof",
    )
    chain = build_chain(
        claim(status=ClaimStatus.HYPOTHESIS, band=ConfidenceBand.HIGHLY_LIKELY, score=88),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(gate_failures=failures),
    )

    assert chain.proven is False
    assert chain.verdict == "not proven"
    assert chain.failed_conditions == failures
    assert chain.band is ConfidenceBand.HIGHLY_LIKELY


def test_a_lead_band_says_how_far_the_evidence_goes_instead_of_how_certain_it_is() -> None:
    chain = build_chain(
        claim(status=ClaimStatus.HYPOTHESIS, band=ConfidenceBand.PROBABLE, score=78),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(gate_failures=("band is probable, needs proven",)),
    )

    assert "not proven" in chain.verdict
    assert "probable is as far as this evidence goes" in chain.verdict


def test_an_unscored_conclusion_is_reported_as_unscored_and_not_as_zero() -> None:
    chain = build_chain(
        claim(status=ClaimStatus.HYPOTHESIS, band=None, score=None),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(gate_failures=("band is unscored, needs proven",)),
    )

    assert "no score has ever been recorded" in chain.verdict
    assert chain.score is None


def test_a_withdrawn_conclusion_keeps_its_chain_and_says_it_was_decided_against() -> None:
    chain = build_chain(
        claim(status=ClaimStatus.REJECTED, band=ConfidenceBand.HIGHLY_LIKELY, score=96),
        (witness("EVD-1", "SRC-1"), witness("EVD-2", "SRC-2")),
        ChainLegs(calculation=arithmetic()),
    )

    assert chain.proven is False
    assert chain.verdict == "withdrawn -- decided against, and kept on the record"
    assert chain.status is ClaimStatus.REJECTED
    assert chain.score == 96  # SPEC §12: rejected conclusions are never erased


def test_no_verdict_gap_or_failure_text_in_a_chain_is_a_percentage() -> None:
    chain = build_chain(
        claim(status=ClaimStatus.HYPOTHESIS, band=ConfidenceBand.POSSIBLE, score=55),
        (witness("EVD-1", "SRC-1", repository=None),),
        ChainLegs(gate_failures=("band is possible, needs proven",)),
    )

    text = " ".join((chain.verdict, *chain.failed_conditions, *chain.gaps))
    assert "%" not in text
    assert chain.score == 55  # a point total against a 100-point budget, not a probability


# ------------------------------------------------------------------ the gaps


def test_a_conclusion_with_no_extract_quoted_says_so_rather_than_showing_an_empty_list() -> None:
    chain = build_chain(claim(), (), ChainLegs())

    assert "no extract is quoted for this conclusion" in chain.gaps
    assert chain.source_count() == 0


def test_a_source_that_names_no_repository_is_counted_as_a_missing_leg() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1", repository=None), witness("EVD-2", "SRC-2")),
        ChainLegs(
            media=(
                ChainMedia(
                    media_id="MED-1",
                    role="scan of the register page",
                    locator="notes/register-12.png",
                    mime_type="image/png",
                    segments=(ChainSegment("SEG-1", "born 1884", 90, "kraken-lite"),),
                ),
            ),
            calculation=arithmetic(),
            trail=(step(1, ProvenanceAction.CREATED, "imported"),),
        ),
    )

    assert chain.gaps == ("1 of 2 sources name no repository",)


def test_media_without_a_transcription_is_a_named_gap_not_a_missing_conclusion() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(media=(ChainMedia("MED-1", "scan", "notes/note-1.png", "image/png"),)),
    )

    assert chain.verdict == "proven"
    assert "no transcription recorded for the attached media" in chain.gaps


def test_a_recorded_conflict_is_reported_as_a_conflict_and_not_as_a_missing_leg() -> None:
    page = ChainMedia(
        media_id="MED-1",
        role="scan of the register page",
        locator="notes/register-12.png",
        mime_type="image/png",
        segments=(ChainSegment("SEG-1", "Aurora, fillo de Jacinto", 96, "kraken-lite"),),
    )
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1", segments=("SEG-1",)),),
        ChainLegs(
            media=(page,),
            conflicts=(conflict(),),
            calculation=arithmetic(),
            trail=(step(1, ProvenanceAction.CREATED, "imported"),),
        ),
    )

    assert chain.gaps == ()
    assert len(chain.conflicts) == 1
    # MINOR and never resolved: recorded and open, but not a leg the chain is missing.
    assert chain.open_conflicts() == chain.conflicts


def test_a_chain_with_no_stored_arithmetic_says_the_total_has_no_parts() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(trail=(step(1, ProvenanceAction.CREATED, "imported"),)),
    )

    assert "no confidence calculation stored: the total has no parts to show" in chain.gaps
    assert chain.calculation == ()


def test_two_quotations_from_one_document_count_as_one_source_two_witnesses() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1"), witness("EVD-2", "SRC-1")),
        ChainLegs(),
    )

    assert len(chain.witnesses) == 2
    assert chain.source_count() == 1


# ------------------------------------------------------------------ the legs themselves


def test_the_reasoning_path_is_kept_in_the_order_the_log_recorded_it() -> None:
    trail = (
        step(1, ProvenanceAction.CREATED, "imported from GEDCOM"),
        step(2, ProvenanceAction.STATUS_CHANGED, "decided proven"),
    )
    chain = build_chain(claim(), (witness("EVD-1", "SRC-1"),), ChainLegs(trail=trail))

    assert [event.reason for event in chain.trail] == ["imported from GEDCOM", "decided proven"]


def test_transcribed_segments_travel_with_the_page_they_came_from() -> None:
    media = ChainMedia(
        media_id="MED-1",
        role="scan of the note",
        locator="notes/note-1.png",
        mime_type="image/png",
        segments=(
            ChainSegment("SEG-1", "Aurora, fillo de Jacinto", 97, "kraken-lite"),
            ChainSegment("SEG-2", "[illegible]", 41, "kraken-lite"),
        ),
        evidence_ids=("EVD-1",),
    )
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1", segments=("SEG-1", "SEG-2")),),
        ChainLegs(media=(media,)),
    )

    assert [segment.confidence for segment in chain.segments()] == [97, 41]
    assert media.is_local is True
    assert media.evidence_ids == ("EVD-1",)


def test_a_remote_file_is_reported_as_remote_so_a_researcher_knows_the_bytes_are_not_here() -> None:
    media = ChainMedia(
        media_id="MED-2",
        role="scan",
        locator="https://archive.example.org/1234.png",
        mime_type="image/png",
    )

    assert media.is_local is False
    assert media.sha256 is None


def test_a_broken_audit_link_is_reported_separately_from_a_missing_leg() -> None:
    chain = build_chain(
        claim(),
        (witness("EVD-1", "SRC-1"),),
        ChainLegs(
            trail=(step(1, ProvenanceAction.CREATED, "imported"),),
            integrity=("entry 2 does not link to the entry before it",),
        ),
    )

    assert chain.integrity == ("entry 2 does not link to the entry before it",)
    assert chain.proven is True  # integrity is reported, and never silently repairs the verdict


def test_a_root_original_is_named_when_the_read_knows_its_title() -> None:
    # SPEC §4: printing `SRC-...` where a title exists makes the researcher go looking.
    chain = build_chain(
        claim(),
        (witness("EVI-1", "SRC-1"),),
        ChainLegs(source_titles={"SRC-1": "Parish register, Santiago (original entry)"}),
    )

    assert chain.original_labels(chain.witnesses[0]) == (
        "Parish register, Santiago (original entry)",
    )


def test_a_root_original_with_no_title_row_keeps_its_id() -> None:
    chain = build_chain(claim(), (witness("EVI-1", "SRC-1"),), ChainLegs())

    # Nothing in the read names that document, so the id is the only honest answer.
    assert chain.original_labels(chain.witnesses[0]) == ("SRC-1",)
