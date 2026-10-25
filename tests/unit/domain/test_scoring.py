"""The score-with-its-explanation value object (SPEC §5, §10).

These are the guards that make "the panel says 97 and the number beside it says 84" impossible
rather than merely unlikely: an explanation is checked against its own total as it is built, so no
caller -- scoring, an import, a screen rebuilding a score from JSON -- can hold a disagreement long
enough to act on it.

Rounding gets its own attention because it decides band edges. `PROVEN` starts at 95, so "is 94.5
proven?" is answered by this one function, for every claim, forever.
"""

from __future__ import annotations

import dataclasses

import pytest
from hypothesis import given
from hypothesis import strategies as st

from genealogy_pro.domain.enums import ConfidenceBand, ScoreComponent
from genealogy_pro.domain.scoring import ComponentScore, ComponentScores, round_half_up

# SPEC §5's default split, used here as plain data. The domain does not know the weights; a test
# needing them from `evidence/policy.py` would be probing the wrong seam.
DEFAULT_WEIGHTS = {
    ScoreComponent.SOURCE_QUALITY: 30,
    ScoreComponent.INDEPENDENCE: 25,
    ScoreComponent.CORROBORATION: 20,
    ScoreComponent.CONSISTENCY: 15,
    ScoreComponent.EVENT_PROXIMITY: 10,
}


def explanation(**values: float) -> tuple[ComponentScore, ...]:
    """All five components at the default weights; each named component takes the value given."""
    filled = {component: values.get(component.value, 1.0) for component in ScoreComponent}
    return tuple(
        ComponentScore(component, filled[component], DEFAULT_WEIGHTS[component])
        for component in ScoreComponent
    )


def built(**values: float) -> ComponentScores:
    parts = explanation(**values)
    return ComponentScores(
        policy_version=1,
        components=parts,
        total=round_half_up(sum(item.points for item in parts)),
    )


# --- rounding -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(0.0, 0), (86.25, 86), (48.5, 49), (94.5, 95), (95.5, 96), (100.0, 100)],
)
def test_halves_round_up_rather_than_to_the_nearest_even_number(
    amount: float, expected: int
) -> None:
    """Python's `round` would give 48 for the middle case and 96 for the one after it.

    94.5 is the case that matters: with banker's rounding, a claim one half-point below the gate
    could land on either side of `PROVEN` depending on whether the integer below is even.
    """
    assert round_half_up(amount) == expected


@given(st.floats(min_value=0.0, max_value=100.0, allow_nan=False))
def test_rounding_never_strays_more_than_half_a_point(amount: float) -> None:
    assert abs(round_half_up(amount) - amount) <= 0.5


# --- one component ---------------------------------------------------------------


def test_a_component_names_itself_through_the_vocabulary_even_from_raw_text() -> None:
    """A panel reading a stored row holds the bare word, not the enum; coercion is what lets it
    build."""
    from_string = ComponentScore("consistency", 0.5, 15)

    assert from_string.component is ScoreComponent.CONSISTENCY
    assert from_string.points == pytest.approx(7.5)


def test_an_invented_component_word_is_refused_and_the_message_names_the_five() -> None:
    with pytest.raises(ValueError, match="ScoreComponent") as excinfo:
        ComponentScore("evidence_count", 0.75, 30)

    message = str(excinfo.value)
    assert "evidence_count" in message
    for component in ScoreComponent:
        assert component.value in message


@pytest.mark.parametrize("value", [-0.001, 1.001, 2.0])
def test_a_component_value_outside_its_weight_is_refused(value: float) -> None:
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        ComponentScore(ScoreComponent.CORROBORATION, value, 20)


@pytest.mark.parametrize("weight", [0, -5])
def test_a_component_cannot_be_stored_with_no_weight(weight: int) -> None:
    """A zero weight is a component silently dropped from the score it claims to explain."""
    with pytest.raises(ValueError, match="weight"):
        ComponentScore(ScoreComponent.CONSISTENCY, 1.0, weight)


# --- an explanation and its number ----------------------------------------------


def test_a_complete_explanation_carries_the_band_its_total_falls_in() -> None:
    scores = built()

    assert scores.total == 100
    assert scores.band is ConfidenceBand.PROVEN
    assert scores.value_for(ScoreComponent.CONSISTENCY) == 1.0


def test_an_explanation_that_does_not_add_up_to_its_total_cannot_be_constructed() -> None:
    """v3's defect, expressed as a constructor that will not return."""
    with pytest.raises(ValueError, match="add up to 100, not 97"):
        ComponentScores(policy_version=1, components=explanation(), total=97)


def test_a_partial_explanation_is_refused_and_names_what_is_missing() -> None:
    """Four of five components still read as an explanation -- and add up to less than the score."""
    parts = tuple(
        item for item in explanation() if item.component is not ScoreComponent.CONSISTENCY
    )

    with pytest.raises(ValueError, match="missing consistency"):
        ComponentScores(
            policy_version=1,
            components=parts,
            total=round_half_up(sum(item.points for item in parts)),
        )


def test_the_same_component_cannot_appear_twice() -> None:
    """Two rows for one axis would collide on the primary key; whichever survived, the explanation
    would no longer account for the number beside it."""
    parts = (*explanation(), ComponentScore(ScoreComponent.CONSISTENCY, 0.2, 15))

    with pytest.raises(ValueError, match="consistency supplied twice"):
        # The total is the honest one for five components; counting the sixth would trip the range
        # guard first and this test would prove nothing about duplicates.
        ComponentScores(policy_version=1, components=parts, total=100)


def test_a_score_must_name_the_policy_that_produced_it() -> None:
    """Without the version there is no way to say which rules made this number, years from now."""
    with pytest.raises(ValueError, match="policy_version"):
        ComponentScores(policy_version=0, components=explanation(), total=100)


def test_an_impossible_total_is_refused_by_the_band_table_itself() -> None:
    """The 0-100 range is declared once (SPEC §5); this reuses that check rather than copying it."""
    with pytest.raises(ValueError, match="0-100"):
        ComponentScores.without_explanation(total=140, policy_version=1)


def test_a_score_without_an_explanation_is_named_as_such_at_the_call_site() -> None:
    scores = ComponentScores.without_explanation(total=71, policy_version=1)

    assert scores.components == ()
    assert scores.band is ConfidenceBand.PROBABLE
    with pytest.raises(StopIteration):
        scores.value_for(ScoreComponent.CONSISTENCY)


def test_gaps_travel_with_the_score_without_becoming_part_of_its_arithmetic() -> None:
    """A gap list says what evidence was missing, not what the claim is: it must not move a band."""
    with_gaps = ComponentScores(
        policy_version=1, components=explanation(), total=100, gaps=("no dates recorded",)
    )

    assert with_gaps.gaps == ("no dates recorded",)
    assert with_gaps.total == built().total


def test_a_score_is_immutable() -> None:
    """A score editable after the fact is one whose audit entry no longer describes it."""
    scores = built()

    with pytest.raises(dataclasses.FrozenInstanceError):
        scores.total = 100  # type: ignore[misc]


# --- properties -----------------------------------------------------------------


@st.composite
def value_vectors(draw: st.DrawFn) -> tuple[ComponentScore, ...]:
    values = [
        draw(st.floats(min_value=0.0, max_value=1.0, allow_nan=False)) for _ in ScoreComponent
    ]
    return tuple(
        ComponentScore(component, value, DEFAULT_WEIGHTS[component])
        for component, value in zip(ScoreComponent, values, strict=True)
    )


@given(value_vectors())
def test_any_complete_explanation_can_be_stored_with_the_total_it_implies(
    parts: tuple[ComponentScore, ...],
) -> None:
    """No combination of legitimate values lands outside the vocabulary or off the band table."""
    scores = ComponentScores(
        policy_version=1,
        components=parts,
        total=round_half_up(sum(item.points for item in parts)),
    )

    assert scores.band is ConfidenceBand.from_score(scores.total)
    assert 0 <= scores.total <= 100


@given(value_vectors(), st.integers(min_value=0, max_value=100))
def test_only_the_total_its_parts_imply_is_accepted(
    parts: tuple[ComponentScore, ...], candidate: int
) -> None:
    """Any other number is refused whatever it is -- off by one counts as much as off by fifty.

    Both totals stay inside 0-100, so the refusal under test is the arithmetic check and never the
    band table's range guard, which has its own test above.
    """
    expected = round_half_up(sum(item.points for item in parts))
    if candidate == expected:
        return

    with pytest.raises(ValueError, match="add up to"):
        ComponentScores(policy_version=1, components=parts, total=candidate)
