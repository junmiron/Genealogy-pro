"""The review-queue routes (Task 1.12; SPEC §6 rule 1).

Four routes, and every one of them calls straight into `genealogy_pro.review.queue`. That is the
whole design: the API has no decision logic of its own, so there is no second path to `proposed_
evidence` that could bypass the actor guard or the proof-gate discipline. A route that "helpfully"
scored or filtered a suggestion would be a place where the rule can be broken quietly.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import (
    AcceptRequest,
    DecisionModel,
    PersonModel,
    ProposalModel,
    QueueEntryModel,
    RejectRequest,
    SourceModel,
)
from genealogy_pro.domain.entities import Person, ProposedEvidence, Source
from genealogy_pro.review.queue import (
    Correction,
    QueueEntry,
    accept,
    entry,
    queue,
    reject,
)


def _proposal(proposal: ProposedEvidence) -> ProposalModel:
    return ProposalModel(
        id=proposal.id,
        source_id=proposal.source_id,
        subject_person_id=proposal.subject_person_id,
        claim_type=proposal.claim_type,
        extracted_text=proposal.extracted_text,
        model_id=proposal.model_id,
        prompt_hash=proposal.prompt_hash,
        status=proposal.status.value,
        value=proposal.value,
        event_date=proposal.event_date,
        media_id=proposal.media_id,
        transcript_segment_ids=list(proposal.transcript_segment_ids),
        page_number=proposal.page_number,
        confidence=proposal.confidence,
        match_status=proposal.match_status,
        match_reason=proposal.match_reason,
        decision_note=proposal.decision_note,
        result_claim_id=proposal.result_claim_id,
        created_at=proposal.created_at,
        decided_at=proposal.decided_at,
    )


def _person(person: Person) -> PersonModel:
    return PersonModel(
        id=person.id,
        label=person.display_name,
        normalized_name=person.normalized_name,
    )


def _source(source: Source) -> SourceModel:
    return SourceModel(
        id=source.id,
        citation=source.citation,
        title=source.title,
        tier=source.tier.name.lower(),
        record_date=source.created_or_published,
    )


def _entry(entry: QueueEntry) -> QueueEntryModel:
    return QueueEntryModel(
        proposal=_proposal(entry.proposal),
        person=_person(entry.person),
        source=_source(entry.source),
    )


#: Every route gets its own connection to the app's own database file.
Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def build_review_router() -> APIRouter:
    """Build the queue router; the database is per-app, not per-router."""
    router = APIRouter(prefix="/api/review", tags=["review"])

    @router.get("/queue", response_model=list[QueueEntryModel])
    def review_queue(
        conn: Database,
        person: str | None = Query(default=None, description="filter to one person id"),
    ) -> list[QueueEntryModel]:
        """Every suggestion still waiting for a person, oldest first."""
        return [_entry(entry) for entry in queue(conn, person_id=person)]

    @router.get("/queue/{proposal_id}", response_model=QueueEntryModel)
    def review_entry(proposal_id: str, conn: Database) -> QueueEntryModel:
        """One suggestion, decided or not, with the context around it."""
        return _entry(entry(conn, proposal_id))

    @router.post("/{proposal_id}/accept", response_model=DecisionModel)
    def accept_proposal(
        proposal_id: str,
        request: AcceptRequest,
        conn: Database,
    ) -> DecisionModel:
        """Endorse a suggestion: it becomes evidence and a draft claim, atomically."""
        decision = accept(
            conn,
            proposal_id,
            note=request.note,
            correction=Correction(value=request.value, event_date=request.event_date),
        )
        return DecisionModel(
            proposal_id=decision.proposal_id,
            outcome=decision.outcome.value,
            evidence_id=decision.evidence_id,
            claim_id=decision.claim_id,
            note=decision.note,
        )

    @router.post("/{proposal_id}/reject", response_model=DecisionModel)
    def reject_proposal(
        proposal_id: str,
        request: RejectRequest,
        conn: Database,
    ) -> DecisionModel:
        """Refuse a suggestion. Nothing is written but the decision and its reason."""
        decision = reject(conn, proposal_id, note=request.note)
        return DecisionModel(
            proposal_id=decision.proposal_id,
            outcome=decision.outcome.value,
            evidence_id=decision.evidence_id,
            claim_id=decision.claim_id,
            note=decision.note,
        )

    return router
