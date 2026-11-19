"""Deterministic identity-match score (SPEC §5, "Other single-valued thresholds").

Signals are in [0, 1]. Each contributes its SPEC §5 weight; the 145-point raw total is normalized
to a 0-100 score. Missing signals contribute zero rather than inventing a match.
"""

from __future__ import annotations

from typing import Final

RAW_WEIGHTS: Final[dict[str, float]] = {
    "parents": 40.0,
    "name": 30.0,
    "birth_year": 20.0,
    "birth_place": 20.0,
    "spouse": 20.0,
    "residence": 15.0,
}
_WEIGHT_TOTAL: Final[float] = sum(RAW_WEIGHTS.values())


def classify(score: int | float) -> str:
    """Return the normative identity band: candidate, manual review, or reject."""
    if score >= 90:
        return "merge_candidate"
    if score >= 70:
        return "manual_review"
    return "reject"


def score_from_signals(signals: dict[str, float]) -> int:
    """Return the SPEC-weighted identity score rounded to an integer in [0, 100]."""
    unknown = set(signals) - RAW_WEIGHTS.keys()
    if unknown:
        raise ValueError(f"unknown identity signals: {', '.join(sorted(unknown))}")
    weighted = 0.0
    for name, weight in RAW_WEIGHTS.items():
        value = signals.get(name, 0.0)
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"identity signal {name!r} must be in [0, 1], got {value}")
        weighted += weight * value
    return round(weighted / _WEIGHT_TOTAL * 100.0)
