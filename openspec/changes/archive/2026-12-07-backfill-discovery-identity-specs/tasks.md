# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/archive-connectors/spec.md` from SPEC §7 free-source findings, §8 archive commands, CAPABILITY-MAP decision 4 and the shipped `providers/` package.
- [x] 1.2 Write `specs/identity-resolution/spec.md` from SPEC §5 identity bands and signal weights, §8 merge commands and the shipped `identity/` package.

## 2. Verification

- [x] 2.1 `openspec validate backfill-discovery-identity-specs --strict` passes ("Change is valid").
- [x] 2.2 Targeted suites pass: `uv run pytest tests/unit/providers tests/unit/identity tests/integration/test_discovery_api.py tests/integration/test_identity_merge_api.py` -> 69 passed.
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `--all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

| Capability | Scenario group | Test file |
|---|---|---|
| archive-connectors | typed provider errors, capability contract | `tests/unit/providers/test_registry.py`, `tests/unit/providers/test_openarchives.py` |
| archive-connectors | terms check and access tier | `tests/unit/providers/test_registry.py`, `tests/unit/providers/test_country_packs.py` |
| archive-connectors | rate limit, cache, recorded fixtures | `tests/unit/providers/test_http.py`, `tests/unit/providers/test_openarchives.py` |
| archive-connectors | discovery writes no conclusion | `tests/integration/test_discovery_api.py` |
| identity-resolution | fixed weights, missing signal, out-of-range refused | `tests/unit/identity/test_score.py` |
| identity-resolution | band boundaries follow the score | `tests/unit/identity/test_score.py` |
| identity-resolution | below-threshold refused, decide once, confirm changes no person | `tests/unit/identity/test_queue.py`, `tests/unit/identity/test_candidate.py` |
| identity-resolution | human decision audited through API | `tests/integration/test_identity_merge_api.py` |

## 3. Follow-up (not this change)

- Batch 6: `graphrag-retrieval`, `research-planner`.
- Batch 7: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
