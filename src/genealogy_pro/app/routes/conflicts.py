"""The contradictions route (Task 1.15; SPEC §9, §14 acceptance 5).

Read-only like every other router. The HTTP layer does not detect anything: it calls
`app.conflict_view`, the same function `gpro conflicts` calls, so a browser panel and a terminal
cannot describe one disagreement in two different ways (ADR-021). The sweep verb exists because the
CLI has it — SPEC §1 requires every capability to be reachable without a browser, and a panel that
could only ever show conflicts somebody found by hand would show an empty screen for a corpus no
one has ever swept.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.conflict_view import (
    ConflictView,
    SweepReport,
    load_conflicts,
    scan_conflicts,
)
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import ConflictModel, ConflictSideModel, ConflictSweepModel

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def to_conflict_model(conflict: ConflictView) -> ConflictModel:
    """The one place a filed disagreement becomes JSON, so no route words it differently."""
    return ConflictModel(
        id=conflict.id,
        subject_label=conflict.subject_label,
        field_name=conflict.field_name,
        severity=conflict.severity,
        explanation=conflict.explanation,
        sides=[
            ConflictSideModel(
                side=side.side,
                assertion=side.assertion,
                claim_id=side.claim_id,
                evidence_id=side.evidence_id,
                owner=side.owner,
                sources=list(side.sources),
            )
            for side in conflict.sides
        ],
        resolved=conflict.resolved,
        outcome=conflict.outcome,
        outcome_label=conflict.outcome_label,
        preferred_side=conflict.preferred_side,
    )


def _report(report: SweepReport) -> ConflictSweepModel:
    return ConflictSweepModel(
        claims_swept=report.claims_swept,
        statements=report.statements,
        conflicts_found=report.conflicts_found,
        filed=report.filed,
        already_on_file=report.already_on_file,
        notes=list(report.notes),
    )


def build_conflict_router() -> APIRouter:
    """Build the contradictions router: what is filed, and the sweep that files it."""
    router = APIRouter(prefix="/api", tags=["contradictions"])

    @router.get("/conflicts", response_model=list[ConflictModel])
    def conflicts(
        conn: Database,
        person: str | None = Query(default=None, description="only one live person (PER-...)"),
        include_resolved: bool = Query(
            default=False, description="show settled disagreements as well as open ones"
        ),
    ) -> list[ConflictModel]:
        """Every disagreement on file, or one person's (SPEC §14 acceptance 5)."""
        return [
            to_conflict_model(conflict)
            for conflict in load_conflicts(conn, person, include_resolved=include_resolved)
        ]

    @router.post("/conflicts/scan", response_model=ConflictSweepModel)
    def scan(
        conn: Database,
        person: str | None = Query(default=None, description="only one live person (PER-...)"),
    ) -> ConflictSweepModel:
        """Compare live conclusions and file what cannot both be true. Re-runnable: a second call
        files nothing new and reports the count that was already there."""
        return _report(scan_conflicts(conn, person))

    return router
