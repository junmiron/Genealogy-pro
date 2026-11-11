"""The proof argument as a printable document (Task 2.2, SPEC §1 story 6).

One conclusion, printed the way a genealogist argues one: what is claimed, what each document says,
where the documents disagree, how the score was built, and what is missing. The numbers come from
the same chain the CLI and the browser show (ADR-019), so a printed page and a screen cannot give a
researcher two answers about one conclusion.

Nothing here decides anything. `evidence.chain` already produced the verdict and the failed
conditions; this module arranges that output on a page.
"""

from __future__ import annotations

from typing import Final

from genealogy_pro.evidence.chain import ProvenanceChain
from genealogy_pro.reports.document import BAND_WORDS, ReportDocument, ReportRow, ReportSection

#: The report's own footer, naming the standard rather than a number. A reader who wants the policy
#: can read it; a reader who wants a percentage is being told the wrong thing (SPEC §4).
FOOTER: Final[str] = (
    "Confidence here is a point total against a named policy, never a percentage and never a "
    "probability. A conclusion is proven only if it meets SPEC §5's conditions, and the ones it "
    "failed are listed on this page."
)


#: What a redacted report prints in place of a quotation. Named once so the row and the caveat
# cannot drift apart.
QUOTATION_WITHHELD: Final[str] = (
    "Quotation withheld: this person is flagged living (AD-13). The document is named so the "
    "source can still be looked up; `gpro gedcom export --include-living` writes the detail."
)


def _strength(chain: ProvenanceChain) -> str:
    """The gate's own word for the conclusion. No number rides on it: the arithmetic has its
    own section, and a strength column that mixes a verdict with a score reads like a grade."""
    return chain.verdict


def _score_caveat(chain: ProvenanceChain) -> str:
    """The band and the point total, named as a total against a policy (SPEC §4, §5)."""
    if chain.band is None or chain.score is None:
        return "No confidence band or arithmetic is stored for this conclusion."
    band = BAND_WORDS.get(chain.band.value, chain.band.value)
    policy = (
        f"policy v{chain.policy_version}"
        if chain.policy_version is not None
        else "a policy version that was not stored"
    )
    return (
        f"Band: {band}. Total {chain.score} points against {policy}. A point total is not a "
        "probability: SPEC §5 decides proof by conditions, not by how high the number is."
    )


def build_proof_argument(chain: ProvenanceChain, *, redacted: bool = False) -> ReportDocument:
    """Turn one chain into a report: claim, witnesses, disagreements, arithmetic, gaps.

    `redacted` marks the subject as living: dates and places inside witness quotations are shown as
    withheld rather than printed (AD-13). The claim itself and the documents that carry it stay,
    because a proof argument with its evidence removed is not a proof argument.
    """
    subject = chain.subject_label or chain.subject_person_id

    witness_rows = tuple(
        ReportRow(
            subject="witness",
            statement=QUOTATION_WITHHELD if redacted else item.extracted_text,
            strength="withheld" if redacted else "quoted",
            source=_source_name(chain, item.source_id),
            withheld=redacted,
        )
        for item in chain.witnesses
    )

    conflict_rows = tuple(
        ReportRow(
            subject="disagreement",
            statement=f"{conflict.field_name}: {conflict.explanation}",
            strength="resolved" if conflict.resolution is not None else "open",
            source=conflict.subject_id,
        )
        for conflict in chain.conflicts
    )

    arithmetic = tuple(
        ReportRow(
            subject=component.component.value,
            statement=f"{component.value:g} of {component.weight} points",
            strength="applied weight",
            source=(
                f"policy v{chain.policy_version}"
                if chain.policy_version is not None
                else "no policy version stored"
            ),
        )
        for component in chain.calculation
    )

    sections = [
        ReportSection(
            heading="The claim",
            rows=(
                ReportRow(
                    subject=subject,
                    statement=chain.claim_type.value,
                    strength=_strength(chain),
                    source=chain.claim_id,
                ),
            ),
            caveat="" if chain.proven else "The gate did not pass: see 'What is missing'.",
        ),
        ReportSection(
            heading="What the documents say",
            rows=witness_rows,
            caveat=(
                "The subject is flagged living, so each quotation is withheld here and named "
                "instead (AD-13). The documents themselves are still listed."
            )
            if redacted
            else f"{chain.source_count()} distinct document(s) quoted.",
        ),
        ReportSection(
            heading="Where the record disagrees with itself",
            rows=conflict_rows,
            caveat="No disagreement filed against this conclusion." if not conflict_rows else "",
        ),
        ReportSection(
            heading="How the score was built",
            rows=arithmetic,
            caveat=_score_caveat(chain)
            if arithmetic
            else "No component arithmetic was stored for this conclusion.",
        ),
        ReportSection(
            heading="What is missing",
            notes=tuple(chain.failed_conditions) + tuple(chain.gaps) + tuple(chain.integrity),
            caveat=(
                "Each line is a leg this chain does not have, named as a fact about the data, "
                "never as a score (SPEC §4)."
            )
            if chain.failed_conditions or chain.gaps or chain.integrity
            else "Every condition the gate checks is present.",
        ),
        ReportSection(
            heading="Trail",
            notes=tuple(
                f"{event.at.isoformat()} — {event.action.value} by {event.actor_kind.value}: "
                f"{event.reason}"
                for event in chain.trail
            ),
            caveat="The audit trail, oldest first (SPEC §12).",
        ),
    ]

    return ReportDocument(
        title=f"Proof argument: {chain.claim_type.value} of {subject}",
        subject=subject,
        generated_from=chain.claim_id,
        reference_year=_reference_year(chain),
        sections=tuple(sections),
        footer=FOOTER,
    )


def _source_name(chain: ProvenanceChain, source_id: str) -> str:
    """The document's title if the chain knows one, otherwise its id — never an invention."""
    return chain.source_titles.get(source_id) or source_id


def _reference_year(chain: ProvenanceChain) -> int | None:
    """The year the trail ends in, which is when this report's facts were last true.

    The living rule needs a reference year and a chain does not carry one. The newest audit entry is
    the honest answer available here: printing today's date against a database last touched six
    years ago would claim more than the report knows. With no trail there is no year to claim, so
    the page says the status is as the record stores it rather than inventing a date.
    """
    return max(event.at.year for event in chain.trail) if chain.trail else None
