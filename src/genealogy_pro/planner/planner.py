"""Deterministic research planner (M4)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from genealogy_pro.domain.entities import ResearchQuestion, ResearchTask
from genealogy_pro.retrieval.engine import hybrid_search

#: Default token budget hint for each task (approximate).
TASK_BUDGET: int = 512

#: Stop words that do not contribute to the plan.
STOP_WORDS: frozenset[str] = frozenset(
    {
        "what",
        "which",
        "who",
        "where",
        "when",
        "why",
        "how",
        "the",
        "a",
        "an",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "and",
        # The verbs a research question is built out of rather than asks about. A plan that says
        # "form a hypothesis about 'was'" reads like a malfunction, and the researcher stops
        # trusting the rest of it. This is a floor, not a complete language stop list: a word that
        # carries no referent in English questions, and nothing more.
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "can",
        "could",
        "should",
        "would",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "his",
        "her",
        "their",
        "its",
        "from",
        "with",
        "by",
        "about",
        "there",
        "that",
        "this",
        "these",
        "those",
        "it",
        "he",
        "she",
        "they",
        "we",
        "you",
        "i",
    }
)

#: Valid research-evidence kinds used by ResearchTask.evidence_type.
EVIDENCE_KIND_SOURCE: str = "source"
EVIDENCE_KIND_EXTRACT: str = "evidence_extract"
EVIDENCE_KIND_CLAIM: str = "claim"
EVIDENCE_KIND_PROOF: str = "proof_argument"

#: Sessions live beside the database, not beside whatever directory the command happened to run
#: in: a plan resumed after `gpro db restore` has to be the plan belonging to that database.
SESSION_SUBDIR: Path = Path(".scratch") / "research_plans"

#: One word of the question. The planner splits on these rather than on whitespace for the same
#: reason the retrieval engine does: a researcher's words are separated by punctuation as often as
#: by spaces, and the word carrying the question mark is usually the one being asked about.
_WORD: Final[re.Pattern[str]] = re.compile(r"\w+", re.UNICODE)


def _question_hash(question: str) -> str:
    """A deterministic key for a research question: same words, same session."""
    return hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]


def _session_path(db_path: Path, question: str) -> Path:
    """The file holding *question*'s resumable session (ADR-034)."""
    directory = db_path.parent / SESSION_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{_question_hash(question)}.json"


def _save_plan(db_path: Path, question: str, tasks: list[ResearchTask]) -> None:
    """Persist *tasks* for *question* so a restart can pick the work up mid-plan.

    Written to a sibling file and swapped into place in one step: a session file cut short by a
    crash mid-write is worse than no session file at all, because it still reads like a plan that
    was started.
    """
    path = _session_path(db_path, question)
    staging = path.with_name(path.name + ".tmp")
    with staging.open("w", encoding="utf-8") as handle:
        json.dump(
            [
                {
                    "id": task.id,
                    "description": task.description,
                    "evidence_type": task.evidence_type,
                    "budget_hint": task.budget_hint,
                    "priority": task.priority,
                    "status": task.status,
                }
                for task in tasks
            ],
            handle,
            indent=2,
        )
    staging.replace(path)


def _load_plan(db_path: Path, question: str) -> list[ResearchTask] | None:
    """Load a persisted plan for *question*: None when there is none, or it cannot be trusted.

    Malformed JSON and unrecognised entries both mean "no session". Rebuilding the plan from the
    rules costs nothing, while trusting a half-written file would answer the researcher with
    whatever the corruption happened to leave behind — and an empty plan is not visibly empty to the
    person reading it.
    """
    path = _session_path(db_path, question)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            entries = json.load(handle)
        if not isinstance(entries, list) or not entries:
            return None
        tasks: list[ResearchTask] = []
        for entry in entries:
            if not isinstance(entry, dict):
                return None
            tasks.append(
                ResearchTask(
                    id=str(entry["id"]),
                    description=str(entry["description"]),
                    evidence_type=str(entry["evidence_type"]),
                    budget_hint=int(entry.get("budget_hint", 512)),
                    priority=int(entry.get("priority", 50)),
                    status=str(entry.get("status", "open")),
                )
            )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    return tasks


def _extract_keywords(question: str) -> list[str]:
    """Return a deterministic list of significant keywords from *question*.

    Split on word characters, not on whitespace: the last word of a question carries its question
    mark, and a whitespace split hands back ``"xoan?"`` — which is not alphabetic, so the one term
    the researcher is asking about would quietly disappear from the plan.
    """
    tokens = _WORD.findall(question.lower())
    keywords = [word for word in tokens if word.isalpha() and word not in STOP_WORDS]
    # Remove duplicates while preserving order (deterministic).
    seen: set[str] = set()
    unique: list[str] = []
    for word in keywords:
        if word not in seen:
            seen.add(word)
            unique.append(word)
    return unique


def _has_dates(question: str) -> bool:
    """Return True if the question contains any digit (a date hint)."""
    return any(ch.isdigit() for ch in question)


def plan(question: ResearchQuestion, db_path: Path) -> list[ResearchTask]:
    """Turn a research question into an ordered task list, or resume the one already started.

    Rules, not a model: keywords taken from the question, a date-filter task if the question carries
    a year, and the fixed shape of retrieve → hypothesise → argue. Two researchers asking the same
    question of the same database get the same plan in the same order, which is what makes a plan
    worth resuming (ADR-034).
    """
    cached = _load_plan(db_path, question.question)
    if cached is not None:
        return cached

    keywords = _extract_keywords(question.question) or [question.question.lower().strip()]
    tasks: list[ResearchTask] = []

    def add(description: str, evidence_type: str, budget_hint: int, priority: int) -> None:
        """Append one task, numbered by position: unique inside the plan, identical across runs."""
        tasks.append(
            ResearchTask(
                id=f"task{len(tasks) + 1:03d}",
                description=description,
                evidence_type=evidence_type,
                budget_hint=budget_hint,
                priority=priority,
                status="open",
            )
        )

    add(
        "Retrieve sources whose title or citation contains any keyword",
        EVIDENCE_KIND_SOURCE,
        TASK_BUDGET,
        10,
    )
    add("Retrieve evidence extracts containing any keyword", EVIDENCE_KIND_EXTRACT, TASK_BUDGET, 20)

    for keyword in keywords:
        add(
            f"Form a hypothesis about '{keyword}' and record it as a claim",
            EVIDENCE_KIND_CLAIM,
            256,
            30,
        )

    if _has_dates(question.question):
        add(
            "Identify date ranges in the question and filter sources by those years",
            EVIDENCE_KIND_SOURCE,
            512,
            40,
        )

    add(
        "Assemble a proof argument linking collected evidence to a conclusion",
        EVIDENCE_KIND_PROOF,
        1024,
        50,
    )

    _save_plan(db_path, question.question, tasks)
    return tasks


#: What the retrieval layer calls a hit, and what a plan task calls the same thing. Without this
#: table the two vocabularies never meet and every gap report is vacuously empty.
RETRIEVAL_KIND_TO_EVIDENCE: dict[str, str] = {
    "source": EVIDENCE_KIND_SOURCE,
    "evidence": EVIDENCE_KIND_EXTRACT,
}


def observed_evidence_kinds(kinds: Iterable[str]) -> set[str]:
    """Retrieval hit kinds (``source``, ``evidence``) as the evidence kinds a plan expects."""
    return {mapped for kind in kinds if (mapped := RETRIEVAL_KIND_TO_EVIDENCE.get(kind))}


@dataclass(frozen=True, slots=True)
class PlanReport:
    """One question: its ordered tasks, what the corpus delivered, and the gap between them."""

    tasks: tuple[ResearchTask, ...]
    observed: frozenset[str]
    gap_report: dict[str, object]


def plan_for_question(
    db_path: Path, question: ResearchQuestion, *, max_results: int = 50
) -> PlanReport:
    """The plan for a question, measured against what the corpus currently returns for it.

    The gap report only means something when *observed* comes from retrieval rather than from the
    plan's own task list, so the CLI and the API share this one call instead of each inventing its
    own idea of what "observed" is (ADR-034).
    """
    tasks = plan(question, db_path)
    hits = hybrid_search(db_path, question.question, max_results=max_results)
    observed = observed_evidence_kinds(item.kind for item in hits.items)
    return PlanReport(
        tasks=tuple(tasks),
        observed=frozenset(observed),
        gap_report=compute_gap_report(tasks, set(observed)),
    )


def compute_gap_report(
    tasks: list[ResearchTask],
    observed_evidence_types: set[str] | None = None,
) -> dict[str, object]:
    """What the plan asks for that the evidence on file has not yet delivered.

    ``observed_evidence_types`` is what a retrieval for this question actually returned. Passing the
    plan's own types back in would report no gaps by construction, so the callers derive it from
    search results instead (ADR-034's gap detection). A type with no task asking for it is absent
    from ``by_type``; a type the tasks ask for that nothing delivered appears under ``missing`` —
    which includes ``claim`` and ``proof_argument`` until a researcher has produced them, because
    the planner cannot invent those on the researcher's behalf.
    """
    observed = observed_evidence_types or set()

    counts: dict[str, int] = {}
    for task in tasks:
        kind = task.evidence_type or "unknown"
        counts[kind] = counts.get(kind, 0) + 1

    missing = sorted(
        kind
        for kind in {task.evidence_type for task in tasks}
        if kind is not None and kind not in observed
    )

    return {"by_type": counts, "total": len(tasks), "missing": missing}
