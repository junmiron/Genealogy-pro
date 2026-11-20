"""Coverage for identity/candidate.py's validation guards (SPEC §11 floor)."""

from __future__ import annotations

import datetime

import pytest

from genealogy_pro.identity.candidate import (
    IdentitySuggestion,
    MergeCandidate,
    MergeCandidateStatus,
)


def _suggestion(**overrides):
    base = {
        "person_a_id": "PER-00000001",
        "person_b_id": "PER-00000002",
        "provider_id": "strata",
        "source_reference": "SRC-00000001",
        "signals": {"name": 0.9},
        "reason": "same name and dates",
    }
    base.update(overrides)
    return IdentitySuggestion(**base)


def _candidate(**overrides):
    base = {
        "id": "MC-00000001",
        "person_a_id": "PER-00000001",
        "person_b_id": "PER-00000002",
        "provider_id": "strata",
        "source_reference": "SRC-00000001",
        "score": 80,
        "signals": {"name": 0.9},
        "reason": "same name and dates",
        "created_at": datetime.datetime(2026, 1, 1),
    }
    base.update(overrides)
    return MergeCandidate(**base)


def test_suggestion_rejects_same_person():
    with pytest.raises(ValueError, match="two different people"):
        _suggestion(person_a_id="PER-00000001", person_b_id="PER-00000001")


def test_suggestion_rejects_missing_provider():
    with pytest.raises(ValueError, match="provider and source record"):
        _suggestion(provider_id="   ")


def test_suggestion_rejects_missing_source():
    with pytest.raises(ValueError, match="provider and source record"):
        _suggestion(source_reference="   ")


def test_suggestion_rejects_empty_reason():
    with pytest.raises(ValueError, match="needs a reason"):
        _suggestion(reason="   ")


def test_candidate_rejects_empty_id():
    with pytest.raises(ValueError, match="needs an id"):
        _candidate(id="   ")


def test_candidate_rejects_missing_person_a():
    with pytest.raises(ValueError, match="needs two people"):
        _candidate(person_a_id="   ")


def test_candidate_rejects_missing_person_b():
    with pytest.raises(ValueError, match="needs two people"):
        _candidate(person_b_id="   ")


def test_candidate_rejects_self_merge():
    with pytest.raises(ValueError, match="against themselves"):
        _candidate(person_a_id="PER-00000001", person_b_id="PER-00000001")


def test_candidate_rejects_score_below_range():
    with pytest.raises(ValueError, match="score must be 0-100"):
        _candidate(score=-1)


def test_candidate_rejects_score_above_range():
    with pytest.raises(ValueError, match="score must be 0-100"):
        _candidate(score=101)


def test_candidate_rejects_missing_provider():
    with pytest.raises(ValueError, match="provider and source record"):
        _candidate(provider_id="   ")


def test_candidate_rejects_missing_source():
    with pytest.raises(ValueError, match="provider and source record"):
        _candidate(source_reference="   ")


def test_candidate_rejects_empty_reason():
    with pytest.raises(ValueError, match="needs a recorded comparison reason"):
        _candidate(reason="   ")


def test_candidate_rejects_pending_with_decided_at():
    import datetime  # noqa: PLC0415

    with pytest.raises(ValueError, match="pending candidate cannot have a decision timestamp"):
        _candidate(status=MergeCandidateStatus.PENDING, decided_at=datetime.datetime(2026, 1, 2))


def test_candidate_rejects_decided_without_decided_at():
    with pytest.raises(ValueError, match="decided candidate needs a decision timestamp"):
        _candidate(status=MergeCandidateStatus.CONFIRMED, decided_at=None)
