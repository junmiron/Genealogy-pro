# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/privacy-export/spec.md` from SPEC §4 privacy fields, §12 sharing boundaries and the shipped `privacy/` package.
- [x] 1.2 Write `specs/reports/spec.md` from SPEC §9, `docs/ui.md` report routes and the shipped `reports/` package.
- [x] 1.3 Write `specs/app-shell-ui/spec.md` from SPEC §9, §13, `docs/ui.md` and the shipped FastAPI host.

## 2. Verification

- [x] 2.1 `openspec validate backfill-privacy-report-ui-specs --strict` passes ("Change is valid").
- [x] 2.2 Targeted suites pass: privacy/reports unit + privacy/export/report/api/chain/serve integration -> 218 passed; read-budget case covered by `tests/integration/test_perf_budgets.py` (16 passed in the batch 3 run).
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `--all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

Every scenario restates behavior a shipped test already asserts. The table names the file that proves each group.

| Capability | Scenario group | Test file |
|---|---|---|
| privacy-export | stored override wins, death decides first, hundred-year window, unknown stays unknown | `tests/unit/privacy/test_living.py` |
| privacy-export | living person redacted, marriage stripped, withheld fields named | `tests/unit/privacy/test_redact.py` |
| privacy-export | export redacted by default, include flag names the rule | `tests/integration/test_export_api.py`, `tests/integration/test_export_command.py`, `tests/integration/test_export_view.py` |
| privacy-export | subject access dossier includes retired rows | `tests/integration/test_privacy_cli.py`, `tests/integration/test_privacy_report_failure_paths.py` |
| privacy-export | retirement keeps row and reason, live claims refuse retirement | `tests/integration/test_provenance_invariants.py` |
| reports | gate word and stored arithmetic, no invented number | `tests/unit/reports/test_argument.py` |
| reports | failed gate names the condition, missing band prints none | `tests/unit/reports/test_argument.py` |
| reports | redacted subject loses quotation | `tests/unit/reports/test_argument.py` |
| reports | identical bytes twice, golden file | `tests/unit/reports/test_argument.py`, `tests/unit/reports/test_document.py` |
| app-shell-ui | startup migration, no build is supported | `tests/integration/test_serve_command.py` |
| app-shell-ui | no verdict in a route, band floor not a parameter | `tests/integration/test_review_api.py`, `tests/integration/test_chain_api.py`, `tests/unit/test_layering.py` |
| app-shell-ui | concurrent requests survive | `tests/integration/test_api_concurrency.py` |
| app-shell-ui | 500-node read inside 200 ms | `tests/integration/test_perf_budgets.py` |

## 3. Follow-up (not this change)

- Batch 5: `archive-connectors`, `identity-resolution`, `graphrag-retrieval`, `research-planner`.
- Batch 6: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
