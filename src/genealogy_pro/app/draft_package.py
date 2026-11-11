"""Turning a chain into the package a model is allowed to read (Task 1.21).

This lives in the shell, not in `ai/`, for a reason the layering tests enforce: `evidence/` is the
reasoning core, and the reasoning core must never be reachable from the model. Reading a chain and
flattening it is a shell job; drafting and guarding are AI-layer jobs. Putting the two in one file
would have made `ai/narrative.py` a consumer of the scoring core, which is exactly the edge SPEC
§12 forbids.

The ordering rules are SPEC's, not a preference. SPEC §5 says the best document governs, so
witnesses come tier-first and then confidence-first. SPEC §4 says both sides of a disagreement are
part of the record, so conflicts are never the first thing dropped. SPEC §5 requires the arithmetic
to be shown, so the components stay ahead of the transcription. The verbatim transcription is the
most droppable leg because the quotation the extract already carries is what the chain scored.
"""

from __future__ import annotations

from collections.abc import Sequence

from genealogy_pro.ai.lmstudio import TokenBudget
from genealogy_pro.ai.narrative import (
    DraftPackage,
    DraftRefused,
    PackageLeg,
    estimate_tokens,
)
from genealogy_pro.domain.enums import SourceTier
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.evidence.chain import ProvenanceChain, claim_word
from genealogy_pro.privacy.redact import QUOTATION_WITHHELD


def _claim_leg(chain: ProvenanceChain) -> PackageLeg:
    """The thesis, in the gate's own words, plus whatever the gate says is missing."""
    text = (
        f"{chain.subject_label or chain.subject_person_id}: "
        f"{claim_word(chain.claim_type)} — the gate says {chain.verdict}."
    )
    if chain.failed_conditions:
        text += " Conditions the evidence does not meet: " + "; ".join(chain.failed_conditions)
    return PackageLeg(kind="claim", ref=chain.claim_id, text=text)


def _witness_leg(witness: SupportedBy, chain: ProvenanceChain, redacted: bool) -> PackageLeg:
    """One extract, with the document behind it and the quotation itself.

    A living subject's quotation is replaced with the rule's own words (AD-13). The document is
    still named, so the argument remains checkable against a source a researcher can go and read;
    what leaves the machine is the citation, not the personal detail inside it.
    """
    parts = [
        f"{witness.source_title} ({witness.citation})",
        f"tier {witness.tier.name.lower()}",
        f"confidence {witness.confidence if witness.confidence is not None else 'unstated'}",
    ]
    if witness.record_date and not redacted:
        parts.append(f"record dated {witness.record_date}")
    if witness.repository_reference:
        parts.append(f"held at {witness.repository_reference}")
    originals = chain.original_labels(witness)
    if originals:
        parts.append("descends from " + ", ".join(originals))
    quote = QUOTATION_WITHHELD if redacted else witness.extracted_text
    return PackageLeg(
        kind="witness",
        ref=witness.evidence_id,
        text=f"{'; '.join(parts)}\nQuote: {quote}",
    )


def _ordered_witnesses(chain: ProvenanceChain) -> Sequence[SupportedBy]:
    """Tier first, then confidence, then id: the order SPEC §5's "best document governs" implies."""
    return sorted(
        chain.witnesses,
        key=lambda witness: (
            witness.tier if isinstance(witness.tier, SourceTier) else SourceTier.ORAL_HISTORY,
            -(witness.confidence or 0),
            witness.evidence_id,
        ),
    )


def _legs(chain: ProvenanceChain, redacted: bool) -> list[PackageLeg]:
    legs = [_claim_leg(chain)]
    legs.extend(_witness_leg(witness, chain, redacted) for witness in _ordered_witnesses(chain))
    for conflict in sorted(chain.open_conflicts(), key=lambda item: item.id):
        sides = " | ".join(f"side {side.side}: {side.assertion}" for side in conflict.sides)
        legs.append(
            PackageLeg(
                kind="conflict",
                ref=conflict.id,
                text=f"{conflict.field_name}: {sides}. {conflict.explanation}",
            )
        )
    legs.extend(
        PackageLeg(
            kind="arithmetic",
            ref=chain.claim_id,
            text=f"{component.component.value} {component.value} of {component.weight} points",
        )
        for component in chain.calculation
    )
    legs.extend(PackageLeg(kind="gap", ref="", text=gap) for gap in chain.gaps)
    for media in chain.media:
        for segment in media.segments:
            legs.append(
                PackageLeg(
                    kind="transcript",
                    ref=segment.segment_id,
                    text=(
                        f"{media.locator or media.media_id}: {QUOTATION_WITHHELD}"
                        if redacted
                        else f"{media.locator or media.media_id}: {segment.text}"
                    ),
                )
            )
    return legs


def build_package(
    chain: ProvenanceChain, budget: TokenBudget, *, redacted: bool = False
) -> DraftPackage:
    """The chain as a priority-ordered, budget-sized package (SPEC §6 rule 4).

    The claim line is the thesis and is never dropped; everything after it competes for the window
    in the order above, and whatever does not fit is named rather than lost.

    A chain with no extract behind it is refused before a model is ever asked: an argument from
    nothing is an assertion, and fluent prose reads like evidence (SPEC 4 - absence is reported,
    not papered over).
    """
    if not chain.witnesses:
        raise DraftRefused(
            f"conclusion {chain.claim_id} has no extract quoted for it, so there is nothing to "
            "argue from - attach an extract, and the chain will say what it is missing"
        )
    legs = _legs(chain, redacted)
    kept: list[PackageLeg] = legs[:1]
    used = estimate_tokens(kept[0].text)
    for leg in legs[1:]:
        cost = estimate_tokens(leg.text)
        if used + cost <= budget.prompt_tokens:
            kept.append(leg)
            used += cost
    return DraftPackage(
        claim_id=chain.claim_id,
        verdict=chain.verdict,
        proven=chain.proven,
        legs=tuple(kept),
        omitted=tuple(leg for leg in legs[1:] if leg not in kept),
    )
