"""Identity scoring is deterministic and follows SPEC §5's weights and bands."""

from __future__ import annotations

import pytest

from genealogy_pro.identity.score import RAW_WEIGHTS, classify, score_from_signals


def test_raw_weights_match_spec150() -> None:
    assert RAW_WEIGHTS == {
        "parents": 40.0,
        "name": 30.0,
        "birth_year": 20.0,
        "birth_place": 20.0,
        "spouse": 20.0,
        "residence": 15.0,
    }


def test_all_signals_score_one_hundred() -> None:
    assert score_from_signals(dict.fromkeys(RAW_WEIGHTS, 1.0)) == 100


def test_no_signals_score_zero() -> None:
    assert score_from_signals({}) == 0


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (100, "merge_candidate"),
        (90, "merge_candidate"),
        (89, "manual_review"),
        (70, "manual_review"),
        (69, "reject"),
        (0, "reject"),
    ],
)
def test_spec150_score_bands(score: int, expected: str) -> None:
    assert classify(score) == expected


def test_missing_signals_contribute_zero_without_inventing_a_match() -> None:
    assert score_from_signals({"name": 1.0}) == 21


def test_unknown_signal_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown identity signals"):
        score_from_signals({"name": 1.0, "model_confidence": 1.0})


@pytest.mark.parametrize("value", [-0.01, 1.01])
def test_signal_outside_unit_interval_is_rejected(value: float) -> None:
    with pytest.raises(ValueError, match="must be in \\[0, 1\\]"):
        score_from_signals({"name": value})
