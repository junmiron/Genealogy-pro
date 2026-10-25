"""Claim validation rules and resolution recommendations (SPEC §5; Task 1.3).

Two things live here because they are neither arithmetic nor a threshold, so they have no home in
`scoring.py` or `policy.py`:

* **the tree-source rule.** SPEC §5 says a T4 user-generated tree record "can never by itself
  satisfy `PROVEN`", and
  :attr:`~genealogy_pro.domain.enums.SourceTier.can_alone_establish_proof` states it -- but
  nothing read that property, so the rule was enforced nowhere. Default weights happen to hide
  this (an all-tree claim caps at 78), which is exactly how an unenforced rule survives: no
  outcome looks wrong until a pack re-weights `source_quality` and hearsay starts scoring as
  proof.
* **recommendations about disagreements.** Task 1.3 asks for advice that preserves both
  alternatives: the researcher adjudicates, and SPEC §4 keeps both sides whatever they decide.

**The proof gate stays in storage** (ADR-004). Nothing here recomputes whether a claim is proven
-- two places making that call is how they begin to disagree, which is the defect class this
project keeps finding. Findings are additive to `ClaimRepository.proof_check()`, which remains
the write-time authority, and complementary to
:attr:`~genealogy_pro.domain.scoring.ComponentScores.gaps`: a gap says what an evidence set is
*missing* (soft, costs points); a Finding says a SPEC rule is being **broken** by what is there.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from genealogy_pro.domain.enums import SourceTier
from genealogy_pro.evidence.contradictions import DetectedConflict
from genealogy_pro.evidence.policy import DEFAULT_POLICY, ConfidencePolicy
from genealogy_pro.evidence.scoring import SupportingRecord, record_strength


class FindingCode(StrEnum):
    """Which rule a finding reports. Groupable by, for a review queue.

    Never persisted: `claim.status` and `claim.band` are what storage records, and these are
    explanations derived on demand -- so renaming one costs no migration and cannot contradict a row
    written under an older name.
    """

    TREE_ONLY_SUPPORT = "tree_only_support"


@dataclass(frozen=True, slots=True)
class Finding:
    """One rule the evidence set violates, phrased as what to do about it."""

    code: FindingCode
    message: str


def _tier_tally(evidence: Sequence[SupportingRecord]) -> str:
    """Counts per tier, in tier order, as ``3 user-generated-tree, 1 oral-history``."""
    counts: dict[SourceTier, int] = {}
    for record in evidence:
        counts[record.tier] = counts.get(record.tier, 0) + 1
    return ", ".join(
        f"{count} {tier.name.lower().replace('_', '-')}"
        for tier, count in sorted(counts.items(), key=lambda item: item[0].value)
    )


def tree_source_promotion(evidence: Sequence[SupportingRecord]) -> Finding | None:
    """Does this conclusion rest only on material that can never establish proof? (SPEC §5.)

    Returns ``None`` as soon as one supporting document was issued by an authority -- parish,
    civil or archive -- because the rule forbids trees and oral tradition *by themselves*, not
    alongside real evidence. That is also why it is a validation rule rather than a scoring
    penalty: one certificate changes everything about a claim built from nine web trees.

    Raises:
        ValueError: an empty evidence set. A claim with no support cannot exist (§4), so arriving
        here with nothing means a caller skipped the join, not that the research is thin -- and
        those two must never read alike.
    """
    if not evidence:
        raise ValueError(
            "cannot validate a conclusion against an empty evidence set; claims are born supported "
            "(SPEC §4), so this is a missing join rather than weak research"
        )
    if any(record.tier.can_alone_establish_proof for record in evidence):
        return None

    return Finding(
        FindingCode.TREE_ONLY_SUPPORT,
        f"all {len(evidence)} supporting document(s) were assembled by other researchers or "
        f"recalled ({_tier_tally(evidence)}); SPEC §5 admits those as a hypothesis only -- the "
        "next step is one civil, parish or archive record that speaks for itself",
    )


def claim_findings(evidence: Sequence[SupportingRecord]) -> tuple[Finding, ...]:
    """Every rule this evidence set violates. Additive to the gate, never a replacement for it."""
    finding = tree_source_promotion(evidence)
    return () if finding is None else (finding,)


# ------------------------------------------------------------------ resolution recommendations


@dataclass(frozen=True, slots=True)
class ResolutionRecommendation:
    """Which alternative the documents favour -- advice that decides nothing.

    `preferred_side` follows the order the pair was compared: **1 is**
    :attr:`DetectedConflict.left`, **2 is** :attr:`DetectedConflict.right`; ``None`` means the
    evidence gives no basis to prefer either. Deliberately *not* a
    :class:`~genealogy_pro.domain.entities.ContradictionResolution`: that type is what a
    researcher records after adjudicating, and handing advice to
    `ContradictionRepository.resolve()` should be a mistake a reader can see rather than one a
    program makes silently.
    """

    preferred_side: int | None
    rationale: str


def recommend_resolution(
    conflict: DetectedConflict,
    *,
    left: SupportingRecord | None = None,
    right: SupportingRecord | None = None,
    policy: ConfidencePolicy = DEFAULT_POLICY,
) -> ResolutionRecommendation:
    """Which side of a disagreement the better document supports -- without settling it.

    Ranking uses scoring's own yardstick
    (:func:`~genealogy_pro.evidence.scoring.record_strength`), so a recommendation can never
    prefer the side `source_quality` would then rank lower; a second scale for "which looks
    better" is how advice and score drift apart. Citation quality governs over tier, and an
    assertion cannot promote a tree or an oral account -- both §5 rules, inherited here rather
    than restated.

    ``preferred_side`` stays ``None`` when either side has no document behind it, or when both weigh
    the same. "No basis to prefer" is the honest answer and a useful one: it says what would settle
    this instead of manufacturing a tiebreak that no policy number authorises -- an unratified
    threshold smuggled in through the back door of a helpful default.

    Args:
        conflict: the disagreement, whose left/right order defines the side numbers returned.
        left: the strongest document behind `conflict.left`, if one exists.
        right: the strongest document behind `conflict.right`, if one exists.
        policy: the tables that rank documents; pass a pack-overridden policy to see what *that*
            standard would prefer (emphasis changes scores, not which document is stronger).
    """
    if left is None and right is None:
        return ResolutionRecommendation(
            None,
            f"neither side of this {conflict.field_name!r} disagreement has a weighable document "
            "behind it; record what asserts each one before choosing between them",
        )
    if left is None or right is None:
        missing = "left" if left is None else "right"
        return ResolutionRecommendation(
            None,
            f"the {missing} side has no weighable document behind it, so nothing can be compared; "
            f"record what asserts {conflict.field_name!r} on that side first",
        )

    left_value = record_strength(left, policy)
    right_value = record_strength(right, policy)

    # Exact comparison is intended: both values come from the policy's fixed tables rather than from
    # measurement, so equal means the same table entry on both sides, not a rounding accident.
    if left_value == right_value:
        return ResolutionRecommendation(
            None,
            f"both sides rest on equally strong evidence ({_describe(left)} against "
            f"{_describe(right)}) under policy {policy.policy_version}; nothing in the ratified "
            "tables prefers either -- what would is a stated citation quality or an "
            "authority-issued record",
        )

    winner, loser, side = (left, right, 1) if left_value > right_value else (right, left, 2)
    return ResolutionRecommendation(
        side,
        f"side {side} rests on {_describe(winner)} while the other rests on {_describe(loser)}, "
        f"weaker under policy {policy.policy_version}; both alternatives stay on file until "
        "this is adjudicated",
    )


def _describe(record: SupportingRecord) -> str:
    """One document as a researcher would name it: its tier, plus any asserted citation quality."""
    tier = record.tier.name.lower().replace("_", "-")
    if record.asserted_quality is None:
        return f"a {tier} source"
    return f"a {tier} source cited at QUALITY_OF_DATA={record.asserted_quality}"
