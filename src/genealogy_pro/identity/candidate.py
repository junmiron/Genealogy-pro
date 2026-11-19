"""Identity merge-candidate vocabulary (M3).

A candidate is a pair of distinct stored people that a free archive result and deterministic
signals suggest might be the same individual. It remains a suggestion until a human decides.
Nothing in this module merges people.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class MergeCandidateStatus(StrEnum):
    """Human-review lifecycle; score bands are derived separately in ``score``."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class IdentitySuggestion:
    """Researcher-observed inputs for scoring a source-backed identity pair."""

    person_a_id: str
    person_b_id: str
    provider_id: str
    source_reference: str
    signals: dict[str, float]
    reason: str

    def __post_init__(self) -> None:
        if self.person_a_id == self.person_b_id:
            raise ValueError("an identity suggestion needs two different people")
        if not self.provider_id.strip() or not self.source_reference.strip():
            raise ValueError("an identity suggestion must cite a provider and source record")
        if not self.reason.strip():
            raise ValueError("an identity suggestion needs a reason")


@dataclass(frozen=True, slots=True)
class MergeCandidate:
    """One source-backed identity suggestion and its reproducible comparison signals."""

    id: str
    person_a_id: str
    person_b_id: str
    provider_id: str
    source_reference: str
    score: int
    signals: dict[str, float]
    reason: str
    created_at: datetime
    status: MergeCandidateStatus = MergeCandidateStatus.PENDING
    decided_at: datetime | None = None
    decision_note: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("a merge candidate needs an id")
        if not self.person_a_id.strip() or not self.person_b_id.strip():
            raise ValueError("a merge candidate needs two people")
        if self.person_a_id == self.person_b_id:
            raise ValueError("a merge candidate cannot propose a person against themselves")
        if not 0 <= self.score <= 100:
            raise ValueError(f"score must be 0-100, got {self.score}")
        if not self.provider_id.strip() or not self.source_reference.strip():
            raise ValueError("a merge candidate must cite its provider and source record")
        if not self.reason.strip():
            raise ValueError("a merge candidate needs a recorded comparison reason")
        if self.status == MergeCandidateStatus.PENDING and self.decided_at is not None:
            raise ValueError("a pending candidate cannot have a decision timestamp")
        if self.status != MergeCandidateStatus.PENDING and self.decided_at is None:
            raise ValueError("a decided candidate needs a decision timestamp")


class MergeCandidateError(RuntimeError):
    """Base for merge-candidate decisions the queue refuses."""


class CandidateNotFoundError(MergeCandidateError):
    """No candidate with the requested id."""


class CandidateNotPendingError(MergeCandidateError):
    """A candidate that already has a human decision cannot be decided again."""


class CandidateBelowThresholdError(MergeCandidateError):
    """A score below the manual-review band is not admitted to the queue."""
