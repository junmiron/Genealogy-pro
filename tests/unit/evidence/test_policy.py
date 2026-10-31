"""Task 1.1 — one versioned confidence policy for the whole app (SPEC §5).

v3 wrote the numbers that decide "proven" into four different places, which is how a single claim
could be proven and not-proven at once. This suite pins the opposite contract:

* every number lives behind one frozen policy object, keyed by ``ScoreComponent``;
* band boundaries stay in ``domain/enums.py``, so these tests assert *agreement* with that table
  rather than restating 95 here and creating a third copy of it;
* pack weight overrides are validated loudly, because a silently changed weight moves conclusions
  without changing any document.

The arithmetic that combines these numbers is Task 1.2; what belongs here is the vocabulary of
numbers itself and the guarantee that nothing else in the codebase owns one.
"""

import pytest

from genealogy_pro.domain.enums import PROOF_GATE, ConfidenceBand, ScoreComponent, SourceTier
from genealogy_pro.evidence import policy as policy_module
from genealogy_pro.evidence.policy import (
    DEFAULT_POLICY,
    POLICY_VERSION,
    ConfidencePolicy,
    PolicyError,
)

# --- weights: the one pack-overridable part of the policy -----------------------


@pytest.mark.parametrize(
    ("component", "weight"),
    [
        (ScoreComponent.SOURCE_QUALITY, 30),
        (ScoreComponent.INDEPENDENCE, 25),
        (ScoreComponent.CORROBORATION, 20),
        (ScoreComponent.CONSISTENCY, 15),
        (ScoreComponent.EVENT_PROXIMITY, 10),
    ],
)
def test_default_weights_match_the_spec(component: ScoreComponent, weight: int) -> None:
    assert DEFAULT_POLICY.weight_for(component) == weight


def test_weights_total_exactly_one_hundred() -> None:
    """The weights are a percentage split, so they must sum to the scale itself. Trim one and every
    score silently loses points; add one and 100 stops meaning certainty."""
    assert sum(DEFAULT_POLICY.weights.values()) == 100


def test_every_component_is_weighted_and_nothing_extra_is() -> None:
    """A sixth component has to be given a weight deliberately — never scored by accident, and
    never quietly left out of the total."""
    assert set(DEFAULT_POLICY.weights) == set(ScoreComponent)


# --- tier scores (SPEC §5 `source_quality`) -------------------------------------


@pytest.mark.parametrize(
    ("tier", "expected"),
    [
        (SourceTier.PRIMARY, 1.00),
        (SourceTier.SECONDARY, 0.80),
        (SourceTier.CONTEMPORARY_NARRATIVE, 0.60),
        (SourceTier.USER_GENERATED_TREE, 0.25),
        (SourceTier.ORAL_HISTORY, 0.10),
    ],
)
def test_tier_scores_match_the_spec(tier: SourceTier, expected: float) -> None:
    assert DEFAULT_POLICY.tier_score(tier) == pytest.approx(expected)


def test_a_tier_with_no_score_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unreachable while the table covers all five tiers -- which is exactly why it is tested, in
    the same shape as domain's band-table test. A missing tier would otherwise raise a bare
    ``KeyError`` from inside scoring, or be defaulted to zero and silently deflate every score that
    cites an oral tradition."""
    trimmed = {
        tier: score
        for tier, score in policy_module._TIER_SCORES.items()
        if tier is not SourceTier.ORAL_HISTORY
    }
    monkeypatch.setattr(policy_module, "_TIER_SCORES", trimmed)

    with pytest.raises(PolicyError, match="ORAL_HISTORY"):
        DEFAULT_POLICY.tier_score(SourceTier.ORAL_HISTORY)


# --- corroboration: v3's example table, normative since SPEC §5 -----------------


@pytest.mark.parametrize(
    ("count", "expected"),
    [(1, 0.20), (2, 0.60), (3, 0.85), (4, 1.00), (7, 1.00)],
)
def test_corroboration_is_the_step_function_from_the_spec(count: int, expected: float) -> None:
    assert DEFAULT_POLICY.corroboration_value(count) == pytest.approx(expected)


@pytest.mark.parametrize("count", [0, -3])
def test_corroboration_refuses_an_empty_evidence_set(count: int) -> None:
    """Zero documents is not "weakly corroborated", it is unscored. Returning 0.20 for the empty
    set would hand an unsupported claim the same floor as a single-source one."""
    with pytest.raises(PolicyError, match="at least one"):
        DEFAULT_POLICY.corroboration_value(count)


# --- event proximity: boundaries inclusive, unknown is not zero -----------------


@pytest.mark.parametrize(
    ("years", "expected"),
    [
        (0, 1.00),
        (1, 1.00),  # "<=1 yr" boundary belongs to the top step
        (2, 0.85),
        (5, 0.85),
        (6, 0.70),
        (15, 0.70),
        (16, 0.60),
        (40, 0.60),
        (41, 0.40),
        (None, 0.40),
    ],
)
def test_event_proximity_steps_and_inclusive_boundaries(years: int | None, expected: float) -> None:
    assert DEFAULT_POLICY.proximity_value(years) == pytest.approx(expected)


def test_an_unknown_creation_date_costs_points_but_is_not_a_zero() -> None:
    """A parish register whose creation date was never recorded is not a *hostile* source. SPEC §5
    puts unknown alongside >40 years at 0.40; conflating it with zero would punish incomplete
    metadata rather than weak evidence."""
    assert DEFAULT_POLICY.proximity_value(None) == pytest.approx(0.40)


@pytest.mark.parametrize("years", [-1, -30])
def test_a_negative_distance_is_refused_rather_than_treated_as_recent(years: int) -> None:
    """Distance is a magnitude, so a negative one means somebody subtracted the wrong way round.
    Letting it through would score it in the "<= 1 year" step and hand an arithmetic bug the top
    mark for freshness."""
    with pytest.raises(PolicyError, match="negative"):
        DEFAULT_POLICY.proximity_value(years)


# --- consistency and independence: the scalars scoring composes -----------------


def test_consistency_values_match_the_spec() -> None:
    """Named fields rather than a new enum: Task 1.3 owns the conflict vocabulary, and inventing a
    second one here is precisely the drift SPEC §5 exists to prevent."""
    assert DEFAULT_POLICY.consistency_no_conflict == pytest.approx(1.0)
    assert DEFAULT_POLICY.consistency_resolved_in_favour == pytest.approx(0.7)
    assert DEFAULT_POLICY.consistency_unresolved_minor == pytest.approx(0.4)
    # Exact zero, deliberately: one unresolved major conflict zeroes this component outright.
    assert DEFAULT_POLICY.consistency_unresolved_major == 0.0


def test_independence_constants_are_named_here_not_in_the_formula() -> None:
    """The clamp itself is Task 1.2's arithmetic; the two numbers it multiplies by are policy, so no
    other module may carry a literal for them."""
    assert DEFAULT_POLICY.independence_per_extra_record_type == pytest.approx(0.5)
    assert DEFAULT_POLICY.independence_per_extra_provider == pytest.approx(0.3)


# --- bands and the proof gate: consumed from domain, never restated -------------


def test_the_proven_floor_is_the_domain_band_boundary() -> None:
    """SPEC §5 forbids a second copy of 95. Policy states the rule by pointing at the band table."""
    assert DEFAULT_POLICY.min_proven_score == ConfidenceBand.PROVEN.lower_bound
    assert DEFAULT_POLICY.band_for(DEFAULT_POLICY.min_proven_score) is ConfidenceBand.PROVEN


def test_the_proof_gate_is_domains_instance() -> None:
    """Storage enforces these counts on every write and may not import the evidence engine, so the
    gate has to stay a single shared object rather than a policy-local copy (ADR-004)."""
    assert DEFAULT_POLICY.proof_gate is PROOF_GATE


@pytest.mark.parametrize("score", range(0, 101))
def test_band_derivation_agrees_with_the_domain_table(score: int) -> None:
    """The acceptance criterion "no threshold literal anywhere else" is a property of the codebase,
    not of one module. This pins the half that policy can be trusted for: it derives bands from the
    ratified table instead of re-implementing it."""
    assert DEFAULT_POLICY.band_for(score) is ConfidenceBand.from_score(score)


# --- versioning -----------------------------------------------------------------


def test_the_policy_is_versioned_and_that_version_is_what_gets_persisted() -> None:
    """`claim.policy_version` and `claim_score_component.policy_version` record which ruleset
    produced a score, so conclusions survive a later change to the numbers."""
    assert POLICY_VERSION == 1
    assert DEFAULT_POLICY.policy_version == POLICY_VERSION


@pytest.mark.parametrize("policy_version", [0, -1])
def test_a_policy_that_cannot_be_recorded_is_refused(policy_version: int) -> None:
    with pytest.raises(PolicyError, match="policy_version"):
        ConfidencePolicy(policy_version=policy_version)


# --- the tree band floor: what a display is allowed to draw --------------------


def test_the_tree_floor_is_the_band_specs_tree_rule_names() -> None:
    """SPEC §3 draws an edge when a claim reaches `PROVEN` or `HIGHLY_LIKELY` (ADR-017).

    The floor is stated by pointing at the band table rather than writing `HIGHLY_LIKELY` in
    three display modules, so a CLI, an API and a browser cannot each decide their own tree.
    """
    assert DEFAULT_POLICY.tree_band_floor is ConfidenceBand.HIGHLY_LIKELY
    assert DEFAULT_POLICY.tree_band_floor.lower_bound == 85


@pytest.mark.parametrize("floor", list(ConfidenceBand))
def test_every_band_can_be_the_floor_and_none_of_them_moves_the_score(
    floor: ConfidenceBand,
) -> None:
    """A pack that wants stricter trees changes one field, and only that field.

    The floor governs what a tree *shows*; it never touches how a score is computed, so the policy
    version -- the thing a stored explanation cites -- stays put. Raising it to `PROVEN` proves
    nothing about the arithmetic: a score of 88 is still 88 and still `HIGHLY_LIKELY`.
    """
    stricter = ConfidencePolicy(tree_band_floor=floor)

    assert stricter.tree_band_floor is floor
    assert stricter.policy_version == DEFAULT_POLICY.policy_version
    assert stricter.band_for(88) is DEFAULT_POLICY.band_for(88)
    # Only a floor identical to the default is still the default ruleset.
    assert stricter.is_default is (floor is ConfidenceBand.HIGHLY_LIKELY)
    assert DEFAULT_POLICY.tree_band_floor is ConfidenceBand.HIGHLY_LIKELY


def test_a_floor_that_is_not_a_band_is_refused_rather_than_treated_as_a_number() -> None:
    """A raw score is not a band: the floor is compared against bands, so 85 means nothing here."""
    with pytest.raises(PolicyError, match="tree_band_floor"):
        ConfidencePolicy(tree_band_floor=85)  # type: ignore[arg-type]


# --- pack weight overrides ------------------------------------------------------


def test_an_override_changes_only_the_named_weights() -> None:
    galician = DEFAULT_POLICY.with_weights(source_quality=35, consistency=10)

    assert galician.weight_for(ScoreComponent.SOURCE_QUALITY) == 35
    assert galician.weight_for(ScoreComponent.CONSISTENCY) == 10
    assert galician.weight_for(ScoreComponent.INDEPENDENCE) == 25


def test_an_override_never_leaks_into_the_default_policy() -> None:
    """Scores persisted years apart must stay explainable. If overriding a weight mutated shared
    state, re-explaining an old claim would use weights that were never in force."""
    DEFAULT_POLICY.with_weights(source_quality=35, consistency=10)

    assert DEFAULT_POLICY.weight_for(ScoreComponent.SOURCE_QUALITY) == 30
    assert DEFAULT_POLICY.weight_for(ScoreComponent.CONSISTENCY) == 15


def test_an_override_is_the_same_ruleset_with_different_numbers() -> None:
    """An override keeps the policy version -- the rules did not change -- but is no longer the
    default, which is how a stored explanation knows it was produced by a tuned pack."""
    overridden = DEFAULT_POLICY.with_weights(independence=20, event_proximity=15)

    assert overridden.policy_version == POLICY_VERSION
    assert overridden.is_default is False
    assert DEFAULT_POLICY.is_default is True


def test_an_unknown_weight_name_is_refused_naming_the_real_ones() -> None:
    """A pack that spells a component wrong would otherwise be ignored, and the score would look
    exactly as it always did."""
    with pytest.raises(PolicyError, match="typo_component") as excinfo:
        DEFAULT_POLICY.with_weights(typo_component=50)

    assert "source_quality" in str(excinfo.value)


@pytest.mark.parametrize("weight", [0, -5])
def test_a_weight_that_cannot_contribute_is_refused(weight: int) -> None:
    with pytest.raises(PolicyError, match="greater than zero"):
        DEFAULT_POLICY.with_weights(consistency=weight)


def test_overrides_must_still_total_one_hundred_and_say_what_they_totaled() -> None:
    """The message names the actual sum: a pack author editing two numbers cannot tell 105 from 95
    by looking at the file, and guessing is how a tuned pack quietly changes every score."""
    with pytest.raises(PolicyError) as excinfo:
        DEFAULT_POLICY.with_weights(source_quality=40)

    assert "total 100" in str(excinfo.value)
    assert "got 110" in str(excinfo.value)


def test_a_directly_constructed_policy_is_validated_too() -> None:
    """`with_weights` is the friendly path. A pack loader may build one straight from a mapping, so
    the invariant lives in construction rather than in whichever helper someone happens to call."""
    with pytest.raises(PolicyError, match="total 100"):
        ConfidencePolicy(weights=dict.fromkeys(ScoreComponent, 1))


def test_a_policy_missing_a_component_is_refused() -> None:
    """Dropping `event_proximity` would silently renormalise nothing and hand every claim a free
    10 points' worth of missing weight."""
    partial = dict.fromkeys(list(ScoreComponent)[:4], 25)

    with pytest.raises(PolicyError, match="event_proximity"):
        ConfidencePolicy(weights=partial)


def test_weights_cannot_be_reached_through_the_dict_they_were_built_from() -> None:
    """The policy *is* the explanation of a stored score. A caller still holding the mapping it was
    constructed from must not be able to change what that score meant afterwards."""
    source_mapping = dict(DEFAULT_POLICY.weights)
    built = ConfidencePolicy(weights=source_mapping)

    source_mapping[ScoreComponent.CONSISTENCY] = 90

    assert built.weight_for(ScoreComponent.CONSISTENCY) == 15
    assert built == DEFAULT_POLICY
