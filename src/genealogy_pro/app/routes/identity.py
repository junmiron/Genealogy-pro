"""Identity merge-candidate review routes (M3).

The route exposes pending candidates and records a human confirmation/rejection. A confirmation
records that decision but does not merge Person rows; there is no automatic merge path.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import (
    IdentityCandidateModel,
    IdentityCandidateRequest,
    IdentityDecisionModel,
    IdentityDecisionRequest,
    IdentityQueueEntryModel,
    PersonModel,
)
from genealogy_pro.identity.candidate import (
    CandidateBelowThresholdError,
    CandidateNotFoundError,
    CandidateNotPendingError,
    IdentitySuggestion,
    MergeCandidate,
)
from genealogy_pro.identity.queue import MergeCandidateRepository
from genealogy_pro.identity.score import classify
from genealogy_pro.storage.repositories import PersonRepository

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def _person_model(conn: sqlite3.Connection, person_id: str) -> PersonModel:
    person = PersonRepository(conn).get(person_id)
    if person is None:
        raise HTTPException(
            status_code=409, detail=f"candidate refers to missing person {person_id}"
        )
    return PersonModel(
        id=person.id,
        label=person.display_name,
        normalized_name=person.normalized_name,
        birth_year=person.birth_year,
        death_year=person.death_year,
        sex=person.sex,
    )


def _entry(conn: sqlite3.Connection, candidate: MergeCandidate) -> IdentityQueueEntryModel:
    return IdentityQueueEntryModel(
        candidate=IdentityCandidateModel(
            id=candidate.id,
            person_a_id=candidate.person_a_id,
            person_b_id=candidate.person_b_id,
            provider_id=candidate.provider_id,
            source_reference=candidate.source_reference,
            score=candidate.score,
            band=classify(candidate.score),
            signals=candidate.signals,
            reason=candidate.reason,
            status=candidate.status.value,
            created_at=candidate.created_at,
        ),
        person_a=_person_model(conn, candidate.person_a_id),
        person_b=_person_model(conn, candidate.person_b_id),
    )


def build_identity_router() -> APIRouter:
    """Build the M3 merge-candidate review API."""
    router = APIRouter(prefix="/api/identity/merge-candidates", tags=["identity"])

    @router.post("", response_model=IdentityQueueEntryModel, status_code=201)
    def propose_candidate(
        request: IdentityCandidateRequest,
        conn: Database,
    ) -> IdentityQueueEntryModel:
        try:
            candidate = MergeCandidateRepository(conn).enqueue(
                IdentitySuggestion(
                    person_a_id=request.person_a_id,
                    person_b_id=request.person_b_id,
                    provider_id=request.provider_id,
                    source_reference=request.source_reference,
                    signals=request.signals,
                    reason=request.reason,
                )
            )
        except CandidateBelowThresholdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _entry(conn, candidate)

    @router.get("/queue", response_model=list[IdentityQueueEntryModel])
    def merge_queue(
        conn: Database,
        person: str | None = Query(default=None, description="filter to one person id"),
    ) -> list[IdentityQueueEntryModel]:
        return [
            _entry(conn, candidate)
            for candidate in MergeCandidateRepository(conn).pending(person_id=person)
        ]

    @router.get("/queue/{candidate_id}", response_model=IdentityQueueEntryModel)
    def merge_candidate(candidate_id: str, conn: Database) -> IdentityQueueEntryModel:
        try:
            candidate = MergeCandidateRepository(conn).get(candidate_id)
        except CandidateNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _entry(conn, candidate)

    @router.post("/{candidate_id}/confirm", response_model=IdentityDecisionModel)
    def confirm_candidate(
        candidate_id: str,
        request: IdentityDecisionRequest,
        conn: Database,
    ) -> IdentityDecisionModel:
        try:
            result = MergeCandidateRepository(conn).confirm(candidate_id, note=request.note)
        except CandidateNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidateNotPendingError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return IdentityDecisionModel(
            candidate_id=result.id,
            outcome=result.status.value,
            note=request.note,
            people_merged=False,
        )

    @router.post("/{candidate_id}/reject", response_model=IdentityDecisionModel)
    def reject_candidate(
        candidate_id: str,
        request: IdentityDecisionRequest,
        conn: Database,
    ) -> IdentityDecisionModel:
        try:
            result = MergeCandidateRepository(conn).reject(candidate_id, note=request.note)
        except CandidateNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidateNotPendingError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return IdentityDecisionModel(
            candidate_id=result.id,
            outcome=result.status.value,
            note=request.note,
            people_merged=False,
        )

    return router
