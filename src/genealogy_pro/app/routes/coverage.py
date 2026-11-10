"""The coverage route (Task 1.17; SPEC §9, §14 acceptance 1a).

Read-only, and deliberately thin: the numbers come from `app.coverage_view`, the same function
`gpro coverage` calls, so a browser panel and a terminal cannot report two different coverage
figures for one database. The route adds no judgement of its own — SPEC §1's "no surface decides
what proven means" applies to a dashboard headline as much as to a chain view.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from genealogy_pro.app.coverage_view import load_coverage
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.schemas import CoverageGapModel, CoverageModel
from genealogy_pro.evidence.coverage import PersonGap

Database = Annotated[sqlite3.Connection, Depends(get_connection)]

#: A screen shows a headline and a short list; the full list is one click (or one CLI call) away.
DEFAULT_GAP_LIMIT = 20


def _gap(gap: PersonGap) -> CoverageGapModel:
    return CoverageGapModel(
        person_id=gap.person_id,
        label=gap.label,
        gaps=list(gap.gaps),
        advice=list(gap.advice),
    )


def build_coverage_router() -> APIRouter:
    """Build the coverage router: the headline, and the ranked gaps behind it."""
    router = APIRouter(prefix="/api", tags=["coverage"])

    @router.get("/coverage", response_model=CoverageModel)
    def coverage(db: Database, limit: int = Query(DEFAULT_GAP_LIMIT, ge=0)) -> CoverageModel:
        report = load_coverage(db)
        gaps = report.gaps if limit == 0 else report.gaps[:limit]
        return CoverageModel(
            headline=report.headline,
            total_people=report.total_people,
            people_with_any_source=report.people_with_any_source,
            people_with_authority_source=report.people_with_authority_source,
            unsourced_people=report.unsourced_people,
            people_with_gaps=len(report.gaps),
            gaps=[_gap(gap) for gap in gaps],
        )

    return router
