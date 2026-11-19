"""`gpro research plan`: the task list behind one research question (M4; ADR-034).

The plan is rules the researcher can read, not a model's guess: the same question over the same
database produces the same tasks in the same order, and the session is written beside the
database so a restart continues the plan instead of starting a new one.

The gap report is the part with teeth. It compares the evidence kinds the plan asks for against what
a retrieval for that question actually returned, so "a claim is still missing here" is a statement
about the corpus rather than a wish — and the CLI and the API ask the same question the same way
(:func:`genealogy_pro.planner.planner.plan_for_question`).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.entities import ResearchQuestion
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.planner.planner import PlanReport, plan_for_question
from genealogy_pro.storage.engine import EngineError


def as_document(question: str, report: PlanReport) -> dict[str, Any]:
    """The plan and its gap report as one JSON-ready document."""
    return {
        "question": question,
        "tasks": [
            {
                "id": task.id,
                "description": task.description,
                "evidence_type": task.evidence_type,
                "budget_hint": task.budget_hint,
                "priority": task.priority,
                "status": task.status,
            }
            for task in report.tasks
        ],
        "observed_evidence": sorted(report.observed),
        "gap_report": report.gap_report,
    }


def handle_research_plan(args: argparse.Namespace) -> int:
    """Print the ordered plan for a question, and the evidence its corpus does not yet deliver."""
    db_path = Path(str(args.db))
    if not db_path.exists():
        print(
            f"gpro research plan: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return EXIT_FAILURE

    question = ResearchQuestion(id=new_id(IdPrefix.RESEARCH_QUESTION), question=str(args.question))
    try:
        report = plan_for_question(db_path, question)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro research plan: cannot read {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(json.dumps(as_document(question.question, report), indent=2, ensure_ascii=False))
    return EXIT_OK


__all__ = ["as_document", "handle_research_plan"]
