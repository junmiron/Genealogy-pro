"""The proof argument built from a chain, without a database (Task 2.2, SPEC §5, §12).

`build_proof_argument` takes the chain the gate already computed. What these tests pin is the shape
of the page: the verdict is the chain's own word, every witness row names a document, the arithmetic
is the stored components with the weights that were actually applied, a missing leg is named rather
than scored, and a living subject's quotations are withheld while the documents stay named.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from genealogy_pro.domain.entities import (
    Contradiction,
    ContradictionResolution,
    ContradictionSide,
    ProvenanceEvent,
)
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    EvidenceType,
    ProvenanceAction,
    ProviderKind,
    ResolutionOutcome,
    ScoreComponent,
    SourceTier,
)
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.domain.scoring import ComponentScore
from genealogy_pro.evidence.chain import ProvenanceChain
from genealogy_pro.reports.argument import QUOTATION_WITHHELD, build_proof_argument

MOMENT: Final[datetime] = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


def witness(text: str, source_id: str, title: str) -> SupportedBy:
    """One extract, with the document and provider it came from."""
    return SupportedBy(
        claim_id="CLM-1",
        evidence_id=f"EVI-{source_id}",
        evidence_type=EvidenceType.BIRTH_DATE,
        extracted_text=text,
        confidence=97,
        transcript_segment_ids=(),
        source_id=source_id,
        source_title=title,
        citation=f"{title}, folio 12",
        record_date="1884",
        repository_reference="Archivo Diocesano",
        retrieved_at="2026-01-04",
        tier=SourceTier.PRIMARY,
        provider_id="PRV-1",
        provider_name="Diocesan Archive",
        provider_kind=ProviderKind.RECORDS,
        root_original_ids=(source_id,),
        quality=30,
        analysis_note="",
    )


def chain(
    *,
    proven: bool = True,
    witnesses: tuple[SupportedBy, ...] = (),
    conflicts: tuple[Contradiction, ...] = (),
    gaps: tuple[str, ...] = (),
    failed: tuple[str, ...] = (),
) -> ProvenanceChain:
    """A chain with the fields a report reads, filled to whatever a test needs."""
    return ProvenanceChain(
        claim_id="CLM-1",
        claim_type=ClaimType.BIRTH,
        subject_person_id="PER-1",
        subject_label="Outeiro, Aurora",
        status=ClaimStatus.PROVEN if proven else ClaimStatus.HYPOTHESIS,
        band=ConfidenceBand.PROVEN if proven else ConfidenceBand.POSSIBLE,
        score=96 if proven else 61,
        policy_version=1,
        verdict="proven" if proven else "not proven",
        proven=proven,
        failed_conditions=failed,
        witnesses=witnesses,
        media=(),
        conflicts=conflicts,
        calculation=(
            ComponentScore(component=ScoreComponent.SOURCE_QUALITY, value=1.0, weight=30),
            ComponentScore(component=ScoreComponent.INDEPENDENCE, value=1.0, weight=25),
        ),
        trail=(
            ProvenanceEvent(
                id="PRV-1",
                at=MOMENT,
                actor_kind=ActorKind.USER,
                action=ProvenanceAction.CREATED,
                entity_id="CLM-1",
                reason="conclusion drawn from two registers",
            ),
        ),
        gaps=gaps,
        source_titles={item.source_id: item.source_title for item in witnesses},
    )


def test_the_claim_row_carries_the_gate_word_and_no_number_of_its_own() -> None:
    document = build_proof_argument(chain())

    claim = document.sections[0]
    assert claim.heading == "The claim"
    assert claim.rows[0].strength == "proven", "the report repeats the gate; it does not grade"
    assert claim.rows[0].subject == "Outeiro, Aurora"
    assert claim.rows[0].source == "CLM-1", "the page names the record it was read from"
    assert claim.caveat == ""


def test_a_conclusion_that_failed_the_gate_says_where_to_look() -> None:
    document = build_proof_argument(
        chain(proven=False, failed=("no primary source for the marriage",)),
    )

    claim = document.sections[0]
    assert claim.rows[0].strength == "not proven"
    assert claim.caveat == "The gate did not pass: see 'What is missing'."

    missing = next(section for section in document.sections if section.heading == "What is missing")
    assert "no primary source for the marriage" in missing.notes
    assert "%" not in missing.caveat


def test_each_witness_row_names_the_document_it_quotes() -> None:
    witnesses = (
        witness("born 12 March 1884", "SRC-1", "Parish register of Santiago"),
        witness("Aurora Outeiro, nacida 1884", "SRC-2", "Civil index, A Coruña"),
    )
    document = build_proof_argument(chain(witnesses=witnesses))

    section = next(
        section for section in document.sections if section.heading == "What the documents say"
    )
    assert [row.source for row in section.rows] == [
        "Parish register of Santiago",
        "Civil index, A Coruña",
    ]
    assert section.caveat == "2 distinct document(s) quoted."
    assert all(row.strength == "quoted" for row in section.rows)


def test_a_living_subject_loses_the_quotation_and_keeps_the_document() -> None:
    """AD-13: withholding must not erase the citation a researcher still needs."""
    document = build_proof_argument(
        chain(witnesses=(witness("born 12 March 1884", "SRC-1", "Parish register of Santiago"),)),
        redacted=True,
    )

    section = next(
        section for section in document.sections if section.heading == "What the documents say"
    )
    assert section.rows[0].statement == QUOTATION_WITHHELD
    assert section.rows[0].source == "Parish register of Santiago"
    assert section.rows[0].withheld
    assert "1884" not in section.rows[0].statement, (
        "a living person's date is not on a printed page"
    )
    assert "flagged living (AD-13)" in section.rows[0].statement


def test_both_sides_of_a_disagreement_survive_a_resolved_one() -> None:
    conflict = Contradiction(
        id="CON-1",
        subject_kind="claim",
        subject_id="CLM-1",
        field_name="birth_year",
        explanation="the register says 1884, the civil index says 1886",
        sides=(
            ContradictionSide(side=1, assertion="1884, from the register", claim_id="CLM-1"),
            ContradictionSide(side=2, assertion="1886, from the index", evidence_id="EVI-2"),
        ),
        resolution=ContradictionResolution(ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1),
    )
    document = build_proof_argument(chain(conflicts=(conflict,)))

    section = next(
        section
        for section in document.sections
        if section.heading == "Where the record disagrees with itself"
    )
    assert section.rows[0].strength == "resolved"
    assert "1884" in section.rows[0].statement
    assert section.caveat == ""
    assert len(section.rows) == 1


def test_the_arithmetic_section_prints_the_weights_that_were_applied() -> None:
    document = build_proof_argument(chain())

    section = next(
        section for section in document.sections if section.heading == "How the score was built"
    )
    assert [row.statement for row in section.rows] == [
        "1 of 30 points",
        "1 of 25 points",
    ]
    assert section.caveat == (
        "Band: Proven. Total 96 points against policy v1. A point total is not a probability: "
        "SPEC §5 decides proof by conditions, not by how high the number is."
    )


def test_a_chain_with_no_stored_arithmetic_says_so() -> None:
    bare = chain()
    bare_calculation = ProvenanceChain(
        claim_id=bare.claim_id,
        claim_type=bare.claim_type,
        subject_person_id=bare.subject_person_id,
        subject_label=bare.subject_label,
        status=bare.status,
        band=None,
        score=None,
        policy_version=None,
        verdict=bare.verdict,
        proven=bare.proven,
        failed_conditions=(),
        witnesses=(),
        media=(),
        conflicts=(),
        calculation=(),
        trail=(),
        gaps=(),
    )
    document = build_proof_argument(bare_calculation)

    section = next(
        section for section in document.sections if section.heading == "How the score was built"
    )
    assert section.caveat == "No component arithmetic was stored for this conclusion."
    assert document.sections[0].rows[0].strength == "proven"
    assert document.reference_year is None, "no audit entries, so no year to claim"


def test_a_score_without_a_band_prints_the_arithmetic_without_naming_a_band() -> None:
    """The legs were stored; the band was not. Neither fact is invented."""
    bare = chain()
    unbandaged = ProvenanceChain(
        claim_id=bare.claim_id,
        claim_type=bare.claim_type,
        subject_person_id=bare.subject_person_id,
        subject_label=bare.subject_label,
        status=bare.status,
        band=None,
        score=None,
        policy_version=bare.policy_version,
        verdict=bare.verdict,
        proven=bare.proven,
        failed_conditions=bare.failed_conditions,
        witnesses=bare.witnesses,
        media=bare.media,
        conflicts=bare.conflicts,
        calculation=bare.calculation,
        trail=bare.trail,
        gaps=bare.gaps,
    )
    document = build_proof_argument(unbandaged)

    section = next(
        section for section in document.sections if section.heading == "How the score was built"
    )
    assert len(section.rows) == 2, "the stored legs are still printed"
    assert section.caveat == ("No confidence band or arithmetic is stored for this conclusion."), (
        "the absence of a band is stated, not filled in with a guess"
    )


def test_the_report_is_identical_when_rendered_twice() -> None:
    witnesses = (witness("born 12 March 1884", "SRC-1", "Parish register of Santiago"),)
    first = build_proof_argument(chain(witnesses=witnesses)).to_html()
    second = build_proof_argument(chain(witnesses=witnesses)).to_html()
    assert first == second


#: SPEC §11's golden-file level: a report is a document, and a document that changes shape
#: between runs is a diff nobody asked for. The fixture is the render of exactly this chain;
#: when the renderer changes, the file changes, and the diff is the review signal.
GOLDEN: Final[Path] = (
    Path(__file__).resolve().parents[2] / "fixtures/reports/proof_argument_golden.html"
)


def test_the_rendered_argument_matches_the_checked_in_golden_file() -> None:
    html = build_proof_argument(chain()).to_html()
    assert html == GOLDEN.read_text(encoding="utf-8"), (
        "the page a researcher prints is not the page the suite reviewed"
    )
    assert "%" not in html.split("</style>", 1)[1], "the golden page carries no percentage either"
