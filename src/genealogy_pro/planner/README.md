# planner

## Overview
`genealogy_pro.planner` turns a natural-language research question into a deterministic, resumable task plan and measures that plan against evidence currently returned by retrieval. It extracts keywords, builds fixed retrieve/hypothesise/argue tasks, persists sessions beside the target database, and computes a gap report.

## Interface
- `TASK_BUDGET` (`512`): default budget hint for retrieval tasks. [`planner.py:TASK_BUDGET`]
- `STOP_WORDS` (`frozenset[str]`): question/function words excluded from keyword extraction. [`planner.py:STOP_WORDS`]
- Evidence kind constants: `EVIDENCE_KIND_SOURCE`, `EVIDENCE_KIND_EXTRACT`, `EVIDENCE_KIND_CLAIM`, `EVIDENCE_KIND_PROOF`. [`planner.py:EVIDENCE_KIND_SOURCE`]
- `SESSION_SUBDIR` (`.scratch/research_plans`): session storage location relative to DB parent. [`planner.py:SESSION_SUBDIR`]
- `_question_hash(question: str) -> str`: deterministic SHA-256-based key for a question. [`planner.py:_question_hash`]
- `_session_path(db_path: Path, question: str) -> Path`: resolves/creates session directory and JSON file path. [`planner.py:_session_path`]
- `_save_plan(db_path: Path, question: str, tasks: list[ResearchTask]) -> None`: writes plan JSON atomically via temp file + replace. [`planner.py:_save_plan`]
- `_load_plan(db_path: Path, question: str) -> list[ResearchTask] | None`: loads persisted plan or returns `None` on missing/invalid data. [`planner.py:_load_plan`]
- `_extract_keywords(question: str) -> list[str]`: Unicode-word extraction, stop-word filtering, de-duplication. [`planner.py:_extract_keywords`]
- `_has_dates(question: str) -> bool`: detects any digit in question. [`planner.py:_has_dates`]
- `plan(question: ResearchQuestion, db_path: Path) -> list[ResearchTask]`: returns cached plan or builds/saves deterministic task list. [`planner.py:plan`]
- `RETRIEVAL_KIND_TO_EVIDENCE`: maps retrieval hit kinds (`source`, `evidence`) to plan evidence kinds. [`planner.py:RETRIEVAL_KIND_TO_EVIDENCE`]
- `observed_evidence_kinds(kinds: Iterable[str]) -> set[str]`: converts retrieval kinds to observed evidence kinds. [`planner.py:observed_evidence_kinds`]
- `PlanReport` (frozen dataclass): `tasks`, `observed`, `gap_report`. [`planner.py:PlanReport`]
- `plan_for_question(db_path: Path, question: ResearchQuestion, *, max_results: int = 50) -> PlanReport`: plans question, runs `hybrid_search`, computes gap report. [`planner.py:plan_for_question`]
- `compute_gap_report(tasks: list[ResearchTask], observed_evidence_types: set[str] | None = None) -> dict[str, object]`: counts requested task types and reports missing observed types. [`planner.py:compute_gap_report`]

## Invariants
- Same question text maps to same session hash/path and same plan shape/order when regenerated. [`planner.py:_question_hash`, `planner.py:plan`]
- Plan generation always includes source retrieval, evidence-extract retrieval, per-keyword hypothesis tasks, optional date-filter task when digits exist, and final proof-argument task. [`planner.py:plan`]
- Persisted plans are only trusted when JSON is a non-empty list of valid task objects; invalid/malformed content is treated as no session. [`planner.py:_load_plan`]
- Session save is atomic (write `*.tmp` then `replace`). [`planner.py:_save_plan`]
- Gap report compares task-requested evidence types against observed retrieval evidence kinds, not against the plan itself. [`planner.py:plan_for_question`, `planner.py:compute_gap_report`]

## Side Effects
- Creates session directory under `db_path.parent/.scratch/research_plans` and reads/writes session JSON files. [`planner.py:_session_path`, `planner.py:_save_plan`, `planner.py:_load_plan`]
- Calls `hybrid_search(db_path, question.question, max_results=...)` to observe current corpus hits. [`planner.py:plan_for_question`]

## Verification
- Run: `pytest`
