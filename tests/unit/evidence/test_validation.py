"""Validation rules and resolution recommendations -- what the score cannot say (Task 1.3).

`recommend_resolution` ranks with scoring's own yardstick, so most of these tests are about two
properties rather than about arithmetic:

* **a recommendation never prefers the side the score would rank lower** -- it must inherit §5's
  rules (citation quality over tier; an assertion cannot promote a tree), not restate them;
* **it decides nothing.** Ties and missing documents answer ``None``: inventing a tiebreak would
  put an unratified threshold into the one decision a researcher should make with their eyes open.

The tree-source rule gets its own group: SPEC §5 states it, and
`SourceTier.can_alone_establish_proof` encodes it; until this module nothing read either, so these
tests are the first place the rule can actually fail.
"""

from __future__ import annotations

import pytest

from genealogy_pro.domain.entities import ContradictionResolution
from genealogy_pro.domain.enums import (
    ComparisonResult,
    ConflictSeverity,
    ResolutionOutcome,
    SourceTier,
)
from genealogy_pro.evidence.contradictions import (
    Assertion,
    AssertionKind,
    DetectedConflict,
    compare_assertions,
)
from genealogy_pro.evidence.policy import DEFAULT_POLICY
from genealogy_pro.evidence.scoring import SupportingRecord
from genealogy_pro.evidence.validation import (
    FindingCode,
    claim_findings,
    recommend_resolution,
    tree_source_promotion,
)


def record(
    tier: SourceTier, *, quality: int | None = None, provider_id: str = "PROV-1"
) -> SupportingRecord:
    return SupportingRecord(
        evidence_id=f"EVI-{tier.value}",
        tier=tier,
        provider_id=provider_id,
        asserted_quality=quality,
    )


def person_conflict() -> DetectedConflict:
    """A real detected conflict: two different people named as the mother."""
    detected = compare_assertions(
        "mother",
        Assertion(
            holder_id="EVI-parish", kind=AssertionKind.PERSON, stated_as="Xose", person_id="PER-1"
        ),
        Assertion(
            holder_id="EVI-civil", kind=AssertionKind.PERSON, stated_as="Manuel", person_id="PER-2"
        ),
    )
    assert detected is not None  # a different id is CONFLICTING; see test_contradictions.py
    return detected


# --- the tree-source rule: SPEC §5's words, enforced for the first time --------------------------


def test_a_conclusion_resting_only_on_web_trees_is_flagged() -> None:
    findings = claim_findings([record(SourceTier.USER_GENERATED_TREE)])

    assert [finding.code for finding in findings] == [FindingCode.TREE_ONLY_SUPPORT]
    assert "1 user-generated-tree" in findings[0].message


def test_oral_history_counts_as_material_that_cannot_establish_proof() -> None:
    """§5 groups trees and recollection together; neither was issued by an authority."""
    finding = tree_source_promotion(
        [record(SourceTier.USER_GENERATED_TREE), record(SourceTier.ORAL_HISTORY)]
    )

    assert finding is not None
    assert "1 user-generated-tree, 1 oral-history" in finding.message


def test_one_authority_issued_record_clears_the_rule() -> None:
    """The rule forbids trees *by themselves*, so a single certificate changes everything."""
    evidence = [record(SourceTier.USER_GENERATED_TREE) for _ in range(4)] + [
        record(SourceTier.PRIMARY)
    ]

    assert tree_source_promotion(evidence) is None
    assert claim_findings(evidence) == ()


@pytest.mark.parametrize(
    "tier", [SourceTier.PRIMARY, SourceTier.SECONDARY, SourceTier.CONTEMPORARY_NARRATIVE]
)
def test_a_tier_issued_by_an_authority_never_trips_it(tier: SourceTier) -> None:
    assert tree_source_promotion([record(tier)]) is None


def test_an_empty_evidence_set_is_reported_as_a_broken_join_not_thin_research() -> None:
    """Claims are born supported (SPEC §4), so nothing here means the caller skipped a query."""
    with pytest.raises(ValueError, match="born supported"):
        tree_source_promotion([])


def test_the_message_names_the_next_step_rather_than_only_the_problem() -> None:
    finding = tree_source_promotion([record(SourceTier.USER_GENERATED_TREE)])

    assert finding is not None
    assert "archive record" in finding.message


# --- recommendations rank with the score's yardstick ---------------------------------------------


def test_the_side_with_the_primary_document_is_preferred() -> None:
    recommendation = recommend_resolution(
        person_conflict(),
        left=record(SourceTier.PRIMARY),
        right=record(SourceTier.USER_GENERATED_TREE),
    )

    assert recommendation.preferred_side == 1
    assert "primary" in recommendation.rationale


def test_the_preference_follows_evidence_not_the_order_arguments_were_entered() -> None:
    conflict = person_conflict()

    forward = recommend_resolution(
        conflict, left=record(SourceTier.PRIMARY), right=record(SourceTier.SECONDARY)
    )
    reversed_ = recommend_resolution(
        conflict, left=record(SourceTier.SECONDARY), right=record(SourceTier.PRIMARY)
    )

    assert (forward.preferred_side, reversed_.preferred_side) == (1, 2)


def test_an_asserted_citation_quality_beats_a_better_tier() -> None:
    """SPEC §5's precedence, inherited from scoring rather than restated here."""
    recommendation = recommend_resolution(
        person_conflict(),
        left=record(SourceTier.CONTEMPORARY_NARRATIVE, quality=3),
        right=record(SourceTier.SECONDARY),
    )

    assert recommendation.preferred_side == 1


def test_typing_a_high_quality_into_a_tree_citation_does_not_make_it_primary() -> None:
    """§5's anti-hearsay rule: an assertion may demote a tree but never promote one."""
    recommendation = recommend_resolution(
        person_conflict(),
        left=record(SourceTier.USER_GENERATED_TREE, quality=3),
        right=record(SourceTier.CONTEMPORARY_NARRATIVE),
    )

    assert recommendation.preferred_side == 2
    assert "user-generated-tree" in recommendation.rationale


def test_equal_evidence_answers_no_basis_rather_than_a_coin_flip() -> None:
    recommendation = recommend_resolution(
        person_conflict(), left=record(SourceTier.PRIMARY), right=record(SourceTier.PRIMARY)
    )

    assert recommendation.preferred_side is None
    assert "equally strong" in recommendation.rationale


@pytest.mark.parametrize("tier", list(SourceTier))
def test_no_pair_of_tiers_prefers_both_sides_or_leaves_the_order_unresolved(
    tier: SourceTier,
) -> None:
    """Antisymmetry over every tier pair: one side, or no basis -- never both, never unstable."""
    conflict = person_conflict()

    for other in SourceTier:
        forward = recommend_resolution(
            conflict, left=record(tier), right=record(other)
        ).preferred_side
        backward = recommend_resolution(
            conflict, left=record(other), right=record(tier)
        ).preferred_side

        assert forward in (1, 2, None)
        if forward is None:
            assert backward is None
        else:
            assert backward == 3 - forward


def test_emphasis_is_not_evidence_so_reweighting_cannot_flip_a_recommendation() -> None:
    """Weights change what a claim scores; they do not change which document is stronger."""
    # Emphasis moved off `source_quality` entirely (weights must still total 100): which document is
    # stronger cannot depend on how much a pack cares about the answer.
    overridden = DEFAULT_POLICY.with_weights(source_quality=20, independence=35)
    conflict = person_conflict()

    standard = recommend_resolution(
        conflict, left=record(SourceTier.PRIMARY), right=record(SourceTier.ORAL_HISTORY)
    )
    emphasised = recommend_resolution(
        conflict,
        left=record(SourceTier.PRIMARY),
        right=record(SourceTier.ORAL_HISTORY),
        policy=overridden,
    )

    assert standard.preferred_side == emphasised.preferred_side == 1


# --- recommendations decide nothing ---------------------------------------------------------------


def test_a_missing_document_answers_no_basis_and_says_what_is_missing() -> None:
    conflict = person_conflict()

    one_sided = recommend_resolution(conflict, left=record(SourceTier.PRIMARY))
    neither = recommend_resolution(conflict)

    assert one_sided.preferred_side is None
    assert "right side" in one_sided.rationale
    assert "neither side" in neither.rationale


def test_a_recommendation_is_not_an_adjudication_and_cannot_be_mistaken_for_one() -> None:
    """`resolve()` takes a ContradictionResolution; advice is a different type on purpose."""
    recommendation = recommend_resolution(
        person_conflict(), left=record(SourceTier.PRIMARY), right=record(SourceTier.ORAL_HISTORY)
    )

    assert not isinstance(recommendation, ContradictionResolution)

    # The refusal has to come from the adjudication type, not from a duck-typed field: an advice
    # object smuggled in as `preferred_side` is refused because it is not side 1 or 2.
    with pytest.raises(ValueError, match="must be 1 or 2"):
        ContradictionResolution(
            outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=recommendation
        )


def test_the_rationale_quotes_the_field_in_dispute_so_it_survives_out_of_context() -> None:
    """This text lands in a review queue beside many conflicts; it has to say what it is about."""
    recommendation = recommend_resolution(person_conflict())

    assert "mother" in recommendation.rationale


def test_a_detected_conflict_carries_the_severity_the_comparison_decided() -> None:
    """Guard against validation quietly re-grading what detection already settled."""
    conflict = person_conflict()

    assert conflict.comparison is ComparisonResult.CONFLICTING
    assert conflict.severity is ConflictSeverity.MAJOR
