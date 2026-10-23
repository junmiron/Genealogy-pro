# Implementation Plan — Genealogy Pro v4

**Status:** M0–M1 detailed · M2–M6 indexed for later expansion
**Authoritative spec:** [../SPEC.md](../SPEC.md) · **Module map:** [../CAPABILITY-MAP.md](../CAPABILITY-MAP.md)
**Task checklist (source of truth for progress):** [todo.md](todo.md)

> Convention to avoid two sources of truth: `plan.md` holds the dependency graph, sequencing rationale,
> risks and full task bodies **for the current milestone only**. `todo.md` holds every task as a checkbox
> with one-line acceptance criteria. Tasks for later milestones are expanded into full bodies when that
> milestone starts — never speculatively.

## Overview

Build the foundation first (M0), then the first usable app (M1): import a MyHeritage GEDCOM without loss,
transcribe handwritten material with a local vision model, review proposed evidence into an evidence-scored
tree that surfaces contradictions instead of hiding them, and export GEDCOM back — all still functional with
LM Studio switched off.

## Architecture decisions affecting sequencing

1. **M0 has zero runtime third-party dependencies.** `sqlite3`, `uuid`, `hashlib`, `difflib`, `argparse` are stdlib; Pydantic v2 appears at API boundaries in M1, FastAPI with the app shell. This keeps the deterministic core small, fast and trivially reproducible — which is what the reproducibility requirement actually needs.
2. **The CLI exists from Task 0.1** (`gpro db init|backup|restore`), stdlib `argparse`. Every later milestone adds subcommands rather than inventing a second entry point.
3. **Integrity rules live in the repository layer**, not the UI or service layer, so no caller can bypass them — including future MCP tools and the AI review-queue promotion path.
4. **High-risk parsing is scheduled first inside M0** (dates, then names), because both poison everything downstream if wrong: `event_proximity` scoring, identity resolution, FAN joins and GEDCOM round-trips all consume them.
5. **Vertical slices from M1 onward.** Each M1 task ends with something a researcher can click, not a layer.

## Dependency graph (M0)

```
Task 0.1 bootstrap (pyproject, CLI skeleton, gates)
    │
    └─→ Task 0.2 domain: ids · enums · entities · invariants
            │
            ├─→ Task 0.3 dates ────────────┐   (high risk — early)
            ├─→ Task 0.4 names ────────────┤
            └─→ Task 0.5 places/jurisdictions ┘
                        │
                        ▼
                Task 0.6 storage engine + migrations
                        │
                        ├─→ Task 0.7 provenance log + guarded repositories
                        │           │
                        │           └─→ Task 0.8 GraphStore port + SQLite adapter
                        │
                        └─→ Task 0.9 FTS5 index + lossless backup/restore
                                    │
                                    ▼
                            Task 0.10 M0 checkpoint + ADRs
```

`normalization/*` depends on `domain` only for types, never on storage — so Tasks 0.3–0.5 are pure-function work and can be built in any order or in parallel. Storage tasks (0.6→0.7→0.8) must be sequential; 0.9 branches off 0.6 and can run alongside 0.7/0.8.

## Milestone index

| Milestone | Modules delivered | Task detail |
|---|---|---|
| **M0 Foundation** | `domain-model`, `normalization`, `storage-sqlite` | Detailed below (Tasks 0.1–0.10) |
| **M1 First usable app** | `evidence-engine`, `gedcom`, `capture-manual`, `region-packs`, `lmstudio-bridge`, `transcription-extraction`, `app-shell-ui`(v0.1) | Phase outline below; bodies written at M1 start |
| M2 Deliverables + privacy | `privacy-export`, `reports` | Indexed in [todo.md](todo.md) |
| M3 Discovery | `archive-connectors`(free sources), `identity-resolution` | Indexed |
| M4 Ask questions | `graphrag-retrieval`, `research-planner` | Indexed |
| M5 Methodology | `fan-analysis`, `migration-analysis` | Indexed |
| M6 Interop | `mcp-server` (+ optional Neo4j/Qdrant adapters) | Indexed |

## Definition of Done (every task, without exception)

- Written test fails before the implementation exists (red), passes after (green), and the suite stays green.
- `uv run pytest -q`, `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src` all clean.
- Coverage on touched deterministic modules does not drop below the SPEC §11 gate (≥95% branch for `normalization/`, `domain/`, later `evidence/policy.py`, `evidence/scoring.py`, `gedcom/`).
- No new lint suppression, no skipped test, no `# type: ignore` without recorded approval.
- Any behaviour/threshold change is reflected in `SPEC.md` in the same commit; threshold changes get an ADR.
- One logical change per commit; commit message says why, not just what.

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Date grammar is wrong or lossy** — genealogical dates are approximate, ranged, dual-dated | High: corrupts scoring + identity silently | Task 0.3 first among logic tasks; property-based round-trip tests; three-valued comparison so "unknown" never becomes "conflicting"; absent components stay `None`, never defaulted |
| **GEDCOM round-trip damages the user's MyHeritage tree** | High: irreplaceable research lost | Tokenizer preserves unknown tags verbatim; byte-stability property test (import→export→import identical); `--dry-run` + repair report before any import; real sample file required before Task 1.6 |
| **VLM transcription hallucinates plausible text** | High: fake evidence, the exact forbidden behaviour | Confidence spans per segment; nothing enters the graph without human acceptance; citation-token validator rejects names/dates absent from source text; `<70` confidence never auto-accepted (SPEC §5) |
| **SQLite recursive CTE performance at depth** | Med: tree views crawl | Depth caps + memoised projection in Task 0.8; benchmark fixture of 25k persons added at M1 checkpoint; Neo4j adapter remains the escape hatch behind the port |
| **LM Studio server disabled / model swapped mid-project** | Low after M0 (no AI dependency) | Preflight command from Task 1.9; every AI feature has a manual equivalent; embedding dim recorded in index metadata with re-index job |
| **Python 3.12 vs system 3.14 wheel mismatch confusion** | Low: broken envs | `uv` pins 3.12 via `.python-version`; documented in README; CI uses the same pin |
| Scope creep from the 19k-line v3 document re-entering | Med: unbuildable surface again | SPEC.md §"Where this spec is silent, v3 is not authoritative — ask"; `docs/legacy/` marked read-only reference only |

## Parallelization

- **Safe in parallel:** Tasks 0.3 / 0.4 / 0.5 (pure functions, disjoint files); later, provider adapters against the frozen interface; report templates against fixed evidence packages.
- **Must be sequential:** migrations (0.6→0.7), anything touching `storage/schema.sql`, backup format changes.
- **Needs coordination first:** GEDCOM ↔ domain mapping table (Task 1.5/1.6 share it) — define the mapping document before splitting parser and serializer work.

## Open questions carried from SPEC §15

Blocking M1 only, not M0: MyHeritage sample GEDCOM (+ whether media are included), note corpus type for transcription defaults, `es-ES` generic fallback pack scope, desktop packaging target, audio-note capture.
