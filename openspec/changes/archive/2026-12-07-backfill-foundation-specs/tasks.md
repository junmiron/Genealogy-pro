# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/domain-model/spec.md` from SPEC §4 and shipped domain code.
- [x] 1.2 Write `specs/normalization/spec.md` from SPEC §4 additions and shipped normalization code.
- [x] 1.3 Write `specs/storage-sqlite/spec.md` from SPEC §4, §12 and shipped storage code.

## 2. Verification

- [x] 2.1 `openspec validate backfill-foundation-specs --strict` passes. (Verified: "Change is valid".)
- [x] 2.2 Targeted suites for the three capabilities (see coverage map). Verified: unit/domain, unit/normalization, unit/storage, unit/evidence/test_projection.py, unit/packs/test_pack_loader.py and the listed integration suites pass. `tests/integration/test_graph_store.py` fails its 25,000-person depth-8 case on this host: 491 ms p95 against the 400 ms budget (the 500-person reconverging case passes). Pre-existing and unrelated to this doc-only change; it is a code/performance defect, not a reason to change the budget or the spec text. Reported to the human.
- [x] 2.3 `python scripts/check_workspace.py --strict` reports no errors.
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Specs were merged with the agent-driven sync (`openspec archive ... --skip-specs`, since the CLI merge is in maintenance mode), then validated with `openspec validate --all --strict`.

## Scenario coverage map

Every scenario in this change already has a shipped test. The table names the file that proves each group; scenarios are behavior-level restatements, not new test names.

| Capability | Scenario group | Test file |
|---|---|---|
| domain-model | competing parentage, rejected claim | `tests/unit/evidence/test_projection.py`, `tests/integration/test_tree_edge_cases.py` |
| domain-model | id prefix validation | `tests/unit/domain/test_ids.py` |
| domain-model | approximate year, undated comparison | `tests/unit/domain/test_dates.py` |
| domain-model | unresolved candidate, moved parish | `tests/unit/domain/test_places.py` |
| domain-model | update records provenance, delete tombstones | `tests/integration/test_provenance_log.py`, `tests/integration/test_tree_edge_cases.py` |
| normalization | surname order, variant rules | `tests/unit/normalization/test_names.py` |
| normalization | unknown rule refused | `tests/unit/packs/test_pack_loader.py` |
| normalization | interpreted date round-trip | `tests/unit/normalization/test_dates.py` |
| normalization | ambiguous place, whitespace collapse | `tests/unit/normalization/test_places.py` |
| storage-sqlite | init migrates once, edited migration refused | `tests/unit/storage/test_migrations.py`, `tests/integration/test_storage_engine.py` |
| storage-sqlite | claim without evidence, proven without path | `tests/integration/test_provenance_invariants.py` |
| storage-sqlite | history survives a backup | `tests/integration/test_backup_restore.py`, `tests/integration/test_provenance_log.py` |
| storage-sqlite | search rebuild | `tests/integration/test_fts.py` |
| storage-sqlite | ancestor edges, depth-8 budget | `tests/integration/test_graph_store.py` |
| storage-sqlite | pack binding validated | `tests/integration/test_pack_wiring.py` |

## 3. Follow-up (not this change)

- Batch 2: `evidence-engine`, `gedcom`, `capture-manual`.
- Batch 3: `region-packs`, `model-bridge`, `transcription-extraction`.
- Batch 4: `privacy-export`, `reports`, `app-shell-ui`.
- Batch 5: `archive-connectors`, `identity-resolution`.
- Batch 6: `graphrag-retrieval`, `research-planner`.
- Batch 7: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
