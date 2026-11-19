"""Human-reviewed identity merge-candidate queue (M3).

Candidates are a separate, source-backed holding table; they are not claims and do not change
Person rows. Every create/decision uses the repository transaction and provenance chain. There is
no automatic merge path: the only transitions are a human confirmation or rejection.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from genealogy_pro.domain.enums import ProvenanceAction
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.identity.candidate import (
    CandidateBelowThresholdError,
    CandidateNotFoundError,
    CandidateNotPendingError,
    IdentitySuggestion,
    MergeCandidate,
    MergeCandidateStatus,
)
from genealogy_pro.identity.score import score_from_signals
from genealogy_pro.storage import provenance_log
from genealogy_pro.storage.codec import from_db_datetime, to_db_datetime
from genealogy_pro.storage.repositories import RepositoryError, _Writer


def _score_candidate(signals: dict[str, float]) -> int:
    score = score_from_signals(signals)
    if score < 70:
        raise CandidateBelowThresholdError(
            f"score {score} is below the 70-point manual-review threshold"
        )
    return score


def _require_pending(candidate_id: str, candidate: MergeCandidate) -> None:
    if candidate.status is not MergeCandidateStatus.PENDING:
        raise CandidateNotPendingError(
            f"merge candidate {candidate_id} was already {candidate.status.value}"
        )


def _require_updated(candidate_id: str, row_count: int) -> None:
    if row_count != 1:
        raise CandidateNotPendingError(f"merge candidate {candidate_id} is no longer pending")


class MergeCandidateRepository(_Writer):
    """Provenance-backed persistence for identity suggestions."""

    def enqueue(
        self, suggestion: IdentitySuggestion, *, at: datetime | None = None
    ) -> MergeCandidate:
        """Record a score-eligible source-backed pair for a person to review."""
        if self._conn.in_transaction:
            raise RepositoryError("candidate creation needs its own transaction")
        moment = at or datetime.now(UTC)
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._require(
                "person", suggestion.person_a_id, why="a merge candidate needs two live people"
            )
            self._require(
                "person", suggestion.person_b_id, why="a merge candidate needs two live people"
            )
            score = _score_candidate(suggestion.signals)
            candidate = MergeCandidate(
                id=new_id(IdPrefix.CANDIDATE),
                person_a_id=suggestion.person_a_id,
                person_b_id=suggestion.person_b_id,
                provider_id=suggestion.provider_id,
                source_reference=suggestion.source_reference,
                score=score,
                signals=suggestion.signals,
                reason=suggestion.reason,
                created_at=moment,
                status=MergeCandidateStatus.PENDING,
            )
            self._apply(
                provenance_log.Mutation(
                    entity_id=candidate.id,
                    action=ProvenanceAction.CREATED,
                    actor_kind=self.actor,
                    after=candidate,
                    reason=suggestion.reason,
                ),
                (
                    (
                        "INSERT INTO identity_merge_candidate "
                        "(id, person_a_id, person_b_id, provider_id, source_reference, score, "
                        "signals_json, reason, status, created_at, decided_at, decision_note) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                        (
                            candidate.id,
                            candidate.person_a_id,
                            candidate.person_b_id,
                            candidate.provider_id,
                            candidate.source_reference,
                            candidate.score,
                            json.dumps(candidate.signals, sort_keys=True, separators=(",", ":")),
                            candidate.reason,
                            candidate.status.value,
                            to_db_datetime(moment),
                        ),
                    ),
                ),
                at=moment,
            )
            self._conn.execute("COMMIT")
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        return candidate

    def get(self, candidate_id: str) -> MergeCandidate:
        row = self._conn.execute(
            "SELECT * FROM identity_merge_candidate WHERE id = ?", (candidate_id,)
        ).fetchone()
        if row is None:
            raise CandidateNotFoundError(f"no merge candidate {candidate_id}")
        return self._from_row(row)

    def pending(self, *, person_id: str | None = None) -> tuple[MergeCandidate, ...]:
        """Read pending candidates in stable oldest-first order, optionally by person."""
        if person_id is None:
            rows = self._conn.execute(
                "SELECT * FROM identity_merge_candidate WHERE status = ? ORDER BY created_at, id",
                (MergeCandidateStatus.PENDING.value,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM identity_merge_candidate WHERE status = ? "
                "AND (person_a_id = ? OR person_b_id = ?) ORDER BY created_at, id",
                (MergeCandidateStatus.PENDING.value, person_id, person_id),
            ).fetchall()
        return tuple(self._from_row(row) for row in rows)

    def confirm(
        self, candidate_id: str, *, note: str, at: datetime | None = None
    ) -> MergeCandidate:
        """Record a human confirmation that both references identify the same individual.

        Confirmation is an auditable review decision, not a physical merge of the two Person rows.
        A future, explicit merge action may build on this decision; no queue operation changes
        identity records.
        """
        return self._decide(
            candidate_id,
            status=MergeCandidateStatus.CONFIRMED,
            action=ProvenanceAction.ACCEPTED,
            note=note,
            at=at,
        )

    def reject(self, candidate_id: str, *, note: str, at: datetime | None = None) -> MergeCandidate:
        """Record a human rejection. Both people remain distinct and untouched."""
        return self._decide(
            candidate_id,
            status=MergeCandidateStatus.REJECTED,
            action=ProvenanceAction.REJECTED,
            note=note,
            at=at,
        )

    def _decide(
        self,
        candidate_id: str,
        *,
        status: MergeCandidateStatus,
        action: ProvenanceAction,
        note: str,
        at: datetime | None,
    ) -> MergeCandidate:
        if not note.strip():
            raise ValueError("a merge-candidate decision needs a reason")
        if self._conn.in_transaction:
            raise RepositoryError("merge-candidate review needs its own transaction")
        moment = at or datetime.now(UTC)
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            before = self.get(candidate_id)
            _require_pending(candidate_id, before)
            after = MergeCandidate(
                id=before.id,
                person_a_id=before.person_a_id,
                person_b_id=before.person_b_id,
                provider_id=before.provider_id,
                source_reference=before.source_reference,
                score=before.score,
                signals=before.signals,
                reason=before.reason,
                status=status,
                created_at=before.created_at,
                decided_at=moment,
                decision_note=note,
            )
            cursor = self._conn.execute(
                "UPDATE identity_merge_candidate SET status = ?, decided_at = ?, "
                "decision_note = ? WHERE id = ? AND status = ?",
                (
                    status.value,
                    to_db_datetime(moment),
                    note,
                    candidate_id,
                    MergeCandidateStatus.PENDING.value,
                ),
            )
            _require_updated(candidate_id, cursor.rowcount)
            provenance_log.append(
                self._conn,
                provenance_log.Mutation(
                    entity_id=after.id,
                    action=action,
                    actor_kind=self.actor,
                    before=before,
                    after=after,
                    reason=note,
                ),
                at=moment,
            )
            self._conn.execute("COMMIT")
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        return after

    @staticmethod
    def _from_row(row: sqlite3.Row) -> MergeCandidate:
        raw_signals = json.loads(str(row["signals_json"]))
        if not isinstance(raw_signals, dict) or not all(
            isinstance(key, str) and isinstance(value, (int, float))
            for key, value in raw_signals.items()
        ):
            raise RepositoryError(f"merge candidate {row['id']} has invalid stored signals")
        signals = {key: float(value) for key, value in raw_signals.items()}
        return MergeCandidate(
            id=str(row["id"]),
            person_a_id=str(row["person_a_id"]),
            person_b_id=str(row["person_b_id"]),
            provider_id=str(row["provider_id"]),
            source_reference=str(row["source_reference"]),
            score=int(row["score"]),
            signals=signals,
            reason=str(row["reason"]),
            status=MergeCandidateStatus(str(row["status"])),
            created_at=from_db_datetime(str(row["created_at"])),
            decided_at=(
                None if row["decided_at"] is None else from_db_datetime(str(row["decided_at"]))
            ),
            decision_note=(None if row["decision_note"] is None else str(row["decision_note"])),
        )
