# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/graphrag-retrieval/spec.md` from SPEC §6, §13 and the shipped `retrieval/` package.
- [x] 1.2 Write `specs/research-planner/spec.md` from the CAPABILITY-MAP planner row and the shipped `planner/` package.

## 2. Verification

- [x] 2.1 `openspec validate backfill-retrieval-planner-specs --strict` passes ("Change is valid").
- [x] 2.2 Targeted suites pass: `uv run pytest tests/unit/retrieval tests/unit/planner tests/integration/test_retrieval_engine.py tests/integration/test_graphrag_api.py tests/unit/ai/test_narrative.py` -> 90 passed.
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `--all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

| Capability | Scenario group | Test file |
|---|---|---|
| graphrag-retrieval | vector half, no vectors means no model | `tests/integration/test_retrieval_engine.py` |
| graphrag-retrieval | small budget refuses, omitted evidence disclosed | `tests/integration/test_retrieval_engine.py`, `tests/integration/test_graphrag_api.py` |
| graphrag-retrieval | nothing matches is a refusal | `tests/integration/test_retrieval_engine.py`, `tests/integration/test_graphrag_api.py` |
| graphrag-retrieval | citation comes from the package | `tests/unit/ai/test_narrative.py` |
| research-planner | same question same plan, date adds a task, stop words | `tests/unit/planner/test_planner.py` |
| research-planner | malformed session ignored, atomic save | `tests/unit/planner/test_planner.py`, `tests/unit/planner/test_planner_coverage.py` |
| research-planner | gap report against observed evidence | `tests/unit/planner/test_planner.py` |

## 3. Follow-up (not this change)

- Batch 7: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
