"""Task 1.2 -- deterministic scoring of a claim from its supporting evidence (SPEC §5).

`score_claim` is a pure function: identical inputs, identical score, no clock, no database, no
model. That is what makes a conclusion re-derivable years later, and it is why the components below
are asserted as numbers rather than ranges -- a genealogist must be able to audit the arithmetic by
hand.

Two things the specification leaves open are pinned here deliberately:

* **Rounding is half-up.** Python's :func:`round` is banker's rounding, so 48.5 would become 48
  while 95.5 became 96 -- two neighbouring claims rounded by different rules for no reason a
  researcher could be told.
* **An asserted citation quality cannot promote a tree.** SPEC §5 lets a researcher's
  `QUALITY_OF_DATA` outrank the source's tier, which is about *within* a document (a register entry
  is primary information for the baptism it records and hearsay for a grandparent named in passing).
  Read as unlimited, it would let someone type "3" into a MyHeritage citation and score an oral
  tradition as primary evidence -- exactly what §5's tree rule forbids. Demotion stays unrestricted.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.domain.enums import ConfidenceBand, ScoreComponent, SourceTier
from genealogy_pro.domain.scoring import ComponentScores
from genealogy_pro.evidence.policy import DEFAULT_POLICY, PolicyError
from genealogy_pro.evidence.scoring import (
    Conflicts,
    SupportingRecord,
    score_claim,
)

_IDS = iter(f"EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5{i:04d}" for i in range(1, 10_000))


def record(**knobs: object) -> SupportingRecord:
    """A supporting record with defaults; each test names only the knob it varies.

    Ids come from a counter rather than being spelled out: nothing here cares *which* id, only that
    two records are not the same document.
    """
    fields: dict[str, object] = {
        "evidence_id": next(_IDS),
        "tier": SourceTier.PRIMARY,
        "provider_id": "PRD-parish",
        "record_type": "parish_baptism",
        "asserted_quality": None,
        "years_since_event": 1,
    }
    fields.update(knobs)
    return SupportingRecord(**fields)


def value_of(breakdown: ComponentScores, component: ScoreComponent) -> float:
    return next(item.value for item in breakdown.components if item.component is component)


# --- worked examples: the arithmetic a researcher can check ---------------------


def test_worked_example_two_documents_from_two_providers_scores_86() -> None:
    """A well-documented birth, and *not* proven -- which is the point of a 95 gate.

    source_quality   max(1.00 T1, 0.80 T2)              = 1.00 -> 30.0
    independence     k=2 types, r=2 providers: .5+.3    = 0.80 -> 20.0
    corroboration    two pieces of evidence             = 0.60 -> 12.0
    consistency      nothing in conflict                = 1.00 -> 15.0
    event_proximity  mean(1.00 at 1 yr, 0.85 at 3 yrs)  = 0.925 -> 9.25
                                                     total = 86.25 -> 86
    """
    breakdown = score_claim(
        [
            record(record_type="parish_baptism", provider_id="PRD-parish", years_since_event=1),
            record(
                evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b8",
                tier=SourceTier.SECONDARY,
                provider_id="PRD-civil",
                record_type="civil_birth",
                years_since_event=3,
            ),
        ]
    )

    assert value_of(breakdown, ScoreComponent.SOURCE_QUALITY) == pytest.approx(1.0)
    assert value_of(breakdown, ScoreComponent.INDEPENDENCE) == pytest.approx(0.8)
    assert value_of(breakdown, ScoreComponent.CORROBORATION) == pytest.approx(0.6)
    assert value_of(breakdown, ScoreComponent.CONSISTENCY) == pytest.approx(1.0)
    assert value_of(breakdown, ScoreComponent.EVENT_PROXIMITY) == pytest.approx(0.925)
    assert breakdown.total == 86
    assert breakdown.band is ConfidenceBand.HIGHLY_LIKELY


def test_four_contemporary_records_from_three_providers_reach_one_hundred() -> None:
    """The ceiling exists, and reaching it needs four documents across three providers and three
    record types -- corroboration saturates at 4, independence at k>=3 with r>=2 (SPEC §5)."""
    records = [
        record(
            evidence_id=f"EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b{i}",
            provider_id=provider,
            record_type=rtype,
            tier=tier,
        )
        for i, (provider, rtype, tier) in enumerate(
            [
                ("PRD-parish", "parish_baptism", SourceTier.PRIMARY),
                ("PRD-civil", "civil_birth", SourceTier.PRIMARY),
                ("PRD-diocese", "parish_baptism", SourceTier.SECONDARY),
                ("PRD-diocese", "notarial_record", SourceTier.CONTEMPORARY_NARRATIVE),
            ],
            start=7,
        )
    ]

    breakdown = score_claim(records)

    assert breakdown.total == 100
    assert breakdown.band is ConfidenceBand.PROVEN


def test_scoring_is_deterministic_for_identical_inputs() -> None:
    records = [record(), record(evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b9")]

    assert score_claim(records) == score_claim(list(reversed(records)))


# --- source_quality: asserted citation quality outranks the tier ----------------


def test_an_asserted_quality_of_three_outranks_a_secondary_tier() -> None:
    """GEDCOM attaches `QUALITY_OF_DATA` to the citation, so one register entry can be primary
    information for a baptism and secondhand for a grandparent named in passing (SPEC §5)."""
    breakdown = score_claim([record(tier=SourceTier.SECONDARY, asserted_quality=3)])

    assert value_of(breakdown, ScoreComponent.SOURCE_QUALITY) == pytest.approx(1.0)


def test_an_asserted_quality_of_zero_outranks_a_primary_tier_downwards() -> None:
    """Demotion is the common direction and must be unrestricted: a primary register that happens to
    report this claim as unreliable hearsay should not score as primary evidence for it."""
    breakdown = score_claim([record(tier=SourceTier.PRIMARY, asserted_quality=0)])

    assert value_of(breakdown, ScoreComponent.SOURCE_QUALITY) == pytest.approx(0.0)


def test_nothing_asserted_is_not_the_same_as_asserting_one() -> None:
    """`NULL` means "nobody looked"; `1` means "a researcher judged this weak". Collapsing them --
    the classic falsy-value bug -- would silently move every unassessed citation in an imported
    tree.
    """
    unstated = score_claim([record(tier=SourceTier.PRIMARY, asserted_quality=None)])
    assessed_weak = score_claim([record(tier=SourceTier.PRIMARY, asserted_quality=1)])

    assert value_of(unstated, ScoreComponent.SOURCE_QUALITY) == pytest.approx(1.0)
    assert value_of(assessed_weak, ScoreComponent.SOURCE_QUALITY) == pytest.approx(0.4)


def test_an_asserted_quality_cannot_promote_a_tree_or_an_oral_tradition() -> None:
    """SPEC §5: a T4 tree or an oral tradition never establishes proof on its own. Typing "3" into a
    citation field is not a civil record, so the assertion may lower what such a source contributes
    but never raise it above its tier."""
    tree = score_claim([record(tier=SourceTier.USER_GENERATED_TREE, asserted_quality=3)])
    oral = score_claim([record(tier=SourceTier.ORAL_HISTORY, asserted_quality=3)])

    assert value_of(tree, ScoreComponent.SOURCE_QUALITY) == pytest.approx(0.25)
    assert value_of(oral, ScoreComponent.SOURCE_QUALITY) == pytest.approx(0.10)


def test_an_asserted_quality_still_lowers_a_tree() -> None:
    tree = score_claim([record(tier=SourceTier.USER_GENERATED_TREE, asserted_quality=0)])

    assert value_of(tree, ScoreComponent.SOURCE_QUALITY) == pytest.approx(0.0)


@pytest.mark.parametrize("quality", [4, -1, 99])
def test_a_quality_outside_the_gedcom_range_is_refused(quality: int) -> None:
    with pytest.raises(PolicyError, match="QUALITY_OF_DATA"):
        score_claim([record(asserted_quality=quality)])


def test_the_best_document_governs_source_quality() -> None:
    """`max`, not `mean`: one primary certificate is not diluted by three weak citations beside it,
    though those still count toward corroboration and independence."""
    breakdown = score_claim(
        [
            record(tier=SourceTier.ORAL_HISTORY),
            record(evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c1", tier=SourceTier.PRIMARY),
        ]
    )

    assert value_of(breakdown, ScoreComponent.SOURCE_QUALITY) == pytest.approx(1.0)


# --- independence: kinds of document and providers, not copies ------------------


def test_two_documents_one_provider_is_half_independent() -> None:
    """SPEC §5's own table: two types from one provider -> 0.5."""
    records = [
        record(record_type="parish_baptism", provider_id="PRD-parish"),
        record(evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c2", record_type="civil_birth"),
    ]

    assert value_of(score_claim(records), ScoreComponent.INDEPENDENCE) == pytest.approx(0.5)


def test_two_documents_two_providers_reach_point_eight() -> None:
    records = [
        record(record_type="parish_baptism", provider_id="PRD-parish"),
        record(
            evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c3",
            record_type="civil_birth",
            provider_id="PRD-civil",
        ),
    ]

    assert value_of(score_claim(records), ScoreComponent.INDEPENDENCE) == pytest.approx(0.8)


def test_a_lone_source_is_not_independent_at_all() -> None:
    assert value_of(score_claim([record()]), ScoreComponent.INDEPENDENCE) == 0.0


def test_unstated_record_types_do_not_count_as_two_kinds_of_document() -> None:
    """An unstated type is a gap in what we recorded, not evidence of a second genre. All unknowns
    collapse into one bucket, so two undated-type sources from two providers score 0.3 -- and the
    breakdown says why (see `gaps`)."""
    records = [
        record(record_type=None, provider_id="PRD-a"),
        record(
            evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c4",
            record_type=None,
            provider_id="PRD-b",
        ),
    ]

    assert value_of(score_claim(records), ScoreComponent.INDEPENDENCE) == pytest.approx(0.3)


def test_three_types_across_providers_saturates_at_one() -> None:
    records = [
        record(record_type="parish_baptism", provider_id="PRD-a"),
        record(
            evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c5",
            record_type="civil_birth",
            provider_id="PRD-b",
        ),
        record(
            evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6c6",
            record_type="notarial_record",
            provider_id="PRD-b",
        ),
    ]

    assert value_of(score_claim(records), ScoreComponent.INDEPENDENCE) == pytest.approx(1.0)


# --- corroboration and proximity -------------------------------------------------


def test_a_single_source_gets_the_floor_and_four_saturate() -> None:
    one = score_claim([record()])
    four = [
        record(evidence_id=f"EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6d{i}", provider_id=f"PRD-{i}")
        for i in range(4)
    ]

    assert value_of(one, ScoreComponent.CORROBORATION) == pytest.approx(0.20)
    assert value_of(score_claim(four), ScoreComponent.CORROBORATION) == pytest.approx(1.0)


def test_an_unknown_document_date_averages_in_rather_than_being_skipped() -> None:
    """Dropping unknowns from the mean would quietly reward a claim for having incomplete metadata;
    SPEC §5 scores them 0.40 and lets them pull the average down."""
    records = [
        record(years_since_event=1),
        record(evidence_id="EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6d9", years_since_event=None),
    ]

    assert value_of(score_claim(records), ScoreComponent.EVENT_PROXIMITY) == pytest.approx(0.70)


def test_an_empty_evidence_set_is_refused_rather_than_scored_zero() -> None:
    """A claim with nothing behind it has no score to explain. Returning 0 would make "unscored" and
    "scored worthless" the same number, and a UI could not tell them apart."""
    with pytest.raises(PolicyError, match="at least one"):
        score_claim([])


# --- consistency: precedence, because conflicts come in mixtures -----------------


def test_an_unresolved_major_conflict_zeroes_the_component_whatever_else_is_true() -> None:
    breakdown = score_claim(
        [record()],
        Conflicts(unresolved_major=1, unresolved_minor=2, resolved_in_favour=True),
    )

    assert value_of(breakdown, ScoreComponent.CONSISTENCY) == 0.0


def test_an_unresolved_minor_conflict_outranks_a_resolved_one() -> None:
    breakdown = score_claim([record()], Conflicts(unresolved_minor=1, resolved_in_favour=True))

    assert value_of(breakdown, ScoreComponent.CONSISTENCY) == pytest.approx(0.4)


def test_a_conflict_resolved_in_this_claims_favour_keeps_most_of_its_weight() -> None:
    breakdown = score_claim([record()], Conflicts(resolved_in_favour=True))

    assert value_of(breakdown, ScoreComponent.CONSISTENCY) == pytest.approx(0.7)


def test_no_conflict_is_full_marks() -> None:
    assert value_of(score_claim([record()]), ScoreComponent.CONSISTENCY) == pytest.approx(1.0)


@pytest.mark.parametrize(("major", "minor"), [(-1, 0), (0, -2)])
def test_negative_conflict_counts_are_refused(major: int, minor: int) -> None:
    with pytest.raises(ValueError, match="negative"):
        Conflicts(unresolved_major=major, unresolved_minor=minor)


# --- rounding, ordering and the policy it all came from --------------------------


def test_halves_round_up_because_banker_rounding_would_pick_two_rules() -> None:
    """One secondary source, contemporary, with a conflict resolved in its favour:

    24.0 + 0.0 + 4.0 + 10.5 + 10.0 = 48.5 -> 49, where Python's round() gives 48 and would give 96
    for 95.5. Two neighbouring claims rounded by opposite rules is not explainable to a researcher.
    """
    assert round(48.5) == 48  # the trap this avoids

    breakdown = score_claim(
        [record(tier=SourceTier.SECONDARY, years_since_event=1)],
        Conflicts(resolved_in_favour=True),
    )

    assert breakdown.total == 49


def test_components_are_reported_in_policy_order_with_their_weights() -> None:
    breakdown = score_claim([record()])

    assert [item.component for item in breakdown.components] == list(ScoreComponent)
    assert [item.weight for item in breakdown.components] == [
        DEFAULT_POLICY.weight_for(component) for component in ScoreComponent
    ]


def test_a_pack_weight_override_changes_the_total_and_says_which_policy_ran() -> None:
    records = [record()]

    default = score_claim(records)
    # Weighting shifted between two components whose values differ (1.0 and 0.0), so the totals must
    # too -- moving weight between two components that are both at full marks would prove nothing.
    tuned = score_claim(
        records, policy=DEFAULT_POLICY.with_weights(source_quality=35, independence=20)
    )

    assert tuned.total != default.total
    assert tuned.policy_version == DEFAULT_POLICY.policy_version


def test_the_breakdown_carries_its_policy_and_every_weight_that_policy_said() -> None:
    """The version rides once on the score; the weights ride per component.

    Storage copies both onto each persisted row, because an explanation read years later has to know
    which rules paired 30 with `source_quality` -- and a pack override changes weights without
    changing the rule set, so the version alone would not say (SPEC §5).
    """
    breakdown = score_claim([record()])

    assert breakdown.policy_version == DEFAULT_POLICY.policy_version
    assert all(
        item.weight == DEFAULT_POLICY.weight_for(item.component) for item in breakdown.components
    )


# --- monotonicity (SPEC §5 acceptance criterion) ---------------------------------


def _records(n: int, *, years: int | None = 1) -> list[SupportingRecord]:
    return [
        record(
            evidence_id=f"EVI-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6{i:02d}",
            provider_id=f"PRD-{i % 3}",
            record_type=("parish_baptism", "civil_birth", "notarial_record")[i % 3],
            years_since_event=years,
        )
        for i in range(n)
    ]


@given(extra=st.integers(min_value=0, max_value=6))
def test_adding_a_contemporary_record_never_lowers_the_score(extra: int) -> None:
    """More evidence may be redundant, but it must never be punished.

    The added record is contemporary (proximity 1.0), so the mean cannot fall; every other component
    is non-decreasing in |E| by construction. Without this property a bug that averaged over the
    wrong
    collection would look like ordinary noise in real data."""
    base = score_claim(_records(1))

    assert score_claim(_records(1 + extra)).total >= base.total


@given(n=st.integers(min_value=1, max_value=8))
def test_components_never_decrease_as_evidence_is_added(n: int) -> None:
    """Component-level monotonicity, stated where it holds: source quality takes a maximum, while
    corroboration and independence grow with distinct kinds and providers. Event proximity is
    deliberately excluded -- an old document genuinely can lower a claim."""

    def component(name: ScoreComponent, records: list[SupportingRecord]) -> float:
        return value_of(score_claim(records), name)

    small = _records(n, years=1)
    large = _records(n + 2, years=1)

    for name in (
        ScoreComponent.SOURCE_QUALITY,
        ScoreComponent.INDEPENDENCE,
        ScoreComponent.CORROBORATION,
    ):
        assert component(name, small) <= component(name, large)


def test_gaps_name_what_is_missing_so_a_low_score_is_actionable() -> None:
    """A 62 with no explanation teaches a researcher nothing. The breakdown carries the reasons a
    component was held down in the same shape the dashboard's coverage-gap list needs."""
    breakdown = score_claim(
        [record(record_type=None, years_since_event=None)],
    )

    assert any("record type" in gap for gap in breakdown.gaps)
    assert any("date" in gap for gap in breakdown.gaps)
