"""The provenance chain route (Task 1.14; SPEC §9, §14 acceptance 4).

Read-only, like every other router: the HTTP layer does not decide what a conclusion means. It asks
`app.chain_view` for the chain and renders it, so a browser click shows the verdict the CLI prints,
the conditions the gate reports, and the legs the chain does not have -- the same rows, the same
wording, no surface with its own opinion (ADR-019).
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends

from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import (
    ChainComponentModel,
    ChainConflictModel,
    ChainMediaModel,
    ChainModel,
    ChainSegmentModel,
    ChainStepModel,
    ChainWitnessModel,
)
from genealogy_pro.domain.entities import Contradiction, ProvenanceEvent
from genealogy_pro.domain.graph import SupportedBy
from genealogy_pro.evidence.chain import ChainMedia, ProvenanceChain
from genealogy_pro.storage.repositories import RecordNotFoundError

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def _witness(chain: ProvenanceChain, witness: SupportedBy) -> ChainWitnessModel:
    return ChainWitnessModel(
        evidence_id=witness.evidence_id,
        evidence_type=witness.evidence_type.value,
        extracted_text=witness.extracted_text,
        confidence=witness.confidence,
        source_id=witness.source_id,
        source_title=witness.source_title,
        citation=witness.citation,
        tier=witness.tier.name.lower(),
        record_date=witness.record_date,
        repository_reference=witness.repository_reference,
        retrieved_at=witness.retrieved_at,
        provider_name=witness.provider_name,
        provider_kind=witness.provider_kind.value,
        root_original_ids=list(witness.root_original_ids),
        root_original_labels=list(chain.original_labels(witness)),
        quality=witness.quality,
        analysis_note=witness.analysis_note,
    )


def _media(item: ChainMedia) -> ChainMediaModel:
    return ChainMediaModel(
        media_id=item.media_id,
        role=item.role,
        locator=item.locator,
        mime_type=item.mime_type,
        sha256=item.sha256,
        captured_at=item.captured_at,
        segments=[
            ChainSegmentModel(
                segment_id=segment.segment_id,
                text=segment.text,
                confidence=segment.confidence,
                model_id=segment.model_id,
            )
            for segment in item.segments
        ],
        evidence_ids=list(item.evidence_ids),
    )


def _conflict(conflict: Contradiction) -> ChainConflictModel:
    return ChainConflictModel(
        contradiction_id=conflict.id,
        field_name=conflict.field_name,
        severity=conflict.severity.value,
        explanation=conflict.explanation,
        sides=[side.assertion for side in conflict.sides],
        resolved=conflict.resolution is not None,
        outcome=None if conflict.resolution is None else conflict.resolution.outcome.value,
    )


def _step(event: ProvenanceEvent) -> ChainStepModel:
    return ChainStepModel(
        at=event.at.isoformat(),
        actor=event.actor_kind.value,
        action=event.action.value,
        reason=event.reason,
    )


def _chain(chain: ProvenanceChain) -> ChainModel:
    return ChainModel(
        claim_id=chain.claim_id,
        claim_type=chain.claim_type.value,
        subject_person_id=chain.subject_person_id,
        subject_label=chain.subject_label,
        status=chain.status.value,
        band=None if chain.band is None else chain.band.value,
        score=chain.score,
        policy_version=chain.policy_version,
        verdict=chain.verdict,
        proven=chain.proven,
        failed_conditions=list(chain.failed_conditions),
        witnesses=[_witness(chain, witness) for witness in chain.witnesses],
        media=[_media(item) for item in chain.media],
        conflicts=[_conflict(conflict) for conflict in chain.conflicts],
        calculation=[
            ChainComponentModel(
                component=item.component.value,
                value=item.value,
                weight=item.weight,
            )
            for item in chain.calculation
        ],
        trail=[_step(event) for event in chain.trail],
        gaps=list(chain.gaps),
        integrity=list(chain.integrity),
    )


def build_chain_router() -> APIRouter:
    """The read-only provenance router: one conclusion, its whole chain, in one call."""
    router = APIRouter(prefix="/api", tags=["provenance"])

    @router.get("/claims/{claim_id}/chain", response_model=ChainModel)
    def claim_chain(claim_id: str, conn: Database) -> ChainModel:
        """SPEC §1 story 5: claim → evidence → source → repository → citation → calculation →
        conflicts → reasoning path, with the failed gate conditions named when it is not proven."""
        found = load_chain(conn, claim_id)
        if found is None:
            raise RecordNotFoundError(f"no live conclusion {claim_id} to explain")
        return _chain(found)

    return router
