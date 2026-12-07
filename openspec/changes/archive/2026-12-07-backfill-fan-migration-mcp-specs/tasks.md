# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/fan-analysis/spec.md` from the CAPABILITY-MAP row and the shipped `fan/` package.
- [x] 1.2 Write `specs/migration-analysis/spec.md` from the CAPABILITY-MAP row and the shipped `migration/` package.
- [x] 1.3 Write `specs/mcp-server/spec.md` from the CAPABILITY-MAP row, SPEC §12 and the shipped `mcp/` package.

## 2. Verification

- [x] 2.1 `openspec validate backfill-fan-migration-mcp-specs --strict` passes ("Change is valid").
- [x] 2.2 Targeted suites pass: `uv run pytest tests/unit/fan tests/unit/migration tests/unit/mcp tests/integration/test_world_map_api.py tests/unit/test_layering.py` -> 44 passed.
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `--all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

| Capability | Scenario group | Test file |
|---|---|---|
| fan-analysis | associate roles only, retired claim contributes nothing | `tests/unit/fan/test_fan_data.py`, `tests/unit/fan/test_fan.py` |
| fan-analysis | strongest pair scores one hundred, band | `tests/unit/fan/test_fan.py` |
| fan-analysis | ego depth, read-only | `tests/unit/fan/test_fan.py`, `tests/unit/fan/test_fan_data.py` |
| migration-analysis | corridor shared by two people | `tests/unit/migration/test_migration.py`, `tests/unit/migration/test_migration_data.py` |
| migration-analysis | unknown place skipped, local geocoder | `tests/unit/migration/test_geocoder.py` |
| migration-analysis | year bounds, map rows | `tests/unit/migration/test_map_service.py`, `tests/integration/test_world_map_api.py` |
| mcp-server | four tools, handlers read only | `tests/unit/mcp/test_mcp_handlers.py`, `tests/unit/test_layering.py` |
| mcp-server | unknown tool refused, notifications silent | `tests/unit/mcp/test_mcp_handlers.py` |
| mcp-server | missing database initialized before serving | `tests/unit/mcp/test_mcp_handlers.py` |

## 3. Follow-up (not this change)

- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
