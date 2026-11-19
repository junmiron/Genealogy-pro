"""The research planner endpoint (M4; ADR-034).

The plan and the gap report come from the same call `gpro research plan` makes, so a question asked
in the browser and the same question asked in a terminal return the same tasks and the same gaps.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from genealogy_pro.app.research_commands import as_document
from genealogy_pro.app.schemas import ResearchPlanRequest, ResearchPlanResponse
from genealogy_pro.domain.entities import ResearchQuestion
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.planner.planner import plan_for_question


def build_research_plan_router() -> APIRouter:
    """One endpoint: a question in, an ordered plan and its gap report out."""
    router = APIRouter(prefix="/api", tags=["research plan"])

    @router.post("/research/plan", response_model=ResearchPlanResponse)
    def research_plan(payload: ResearchPlanRequest, request: Request) -> ResearchPlanResponse:
        question = ResearchQuestion(
            id=new_id(IdPrefix.RESEARCH_QUESTION), question=payload.question
        )
        report = plan_for_question(request.app.state.db_path, question)
        return ResearchPlanResponse(**as_document(question.question, report))

    return router
