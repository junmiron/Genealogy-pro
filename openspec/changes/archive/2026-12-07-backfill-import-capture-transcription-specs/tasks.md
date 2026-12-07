# Tasks

## 1. Backfill specs

- [x] 1.1 Write `specs/gedcom/spec.md` from SPEC §4 import identity, §8 GEDCOM commands, §13 import budget and the shipped importer/exporter.
- [x] 1.2 Write `specs/capture-manual/spec.md` from SPEC §8 capture surfaces and the shipped `capture/` package.
- [x] 1.3 Write `specs/transcription-extraction/spec.md` from SPEC §5 review bands, §6 rules, §13 transcription budget and the shipped `ai/` + `review/` packages.

## 2. Verification

- [x] 2.1 `openspec validate backfill-import-capture-transcription-specs --strict` passes ("Change is valid"; `--all --strict` reports 11 passed).
- [x] 2.2 Targeted suites pass: gedcom unit, transcription/extraction unit, import/export/capture/media/review integration -> 428 passed; `tests/integration/test_perf_budgets.py tests/integration/test_ai_recorded_fixtures.py` -> 16 passed, including the 30k import minute.
- [x] 2.3 `uv run python scripts/check_workspace.py --strict` reports 0 error(s), 0 warning(s).
- [x] 2.4 Sync delta specs into `openspec/specs/` and archive the change; `openspec list` shows it inactive. Merged with the agent-driven sync, validated with `--all --strict`, then archived with `openspec archive ... --skip-specs`.

## Scenario coverage map

Every scenario restates behavior a shipped test already asserts. The table names the file that proves each group.

| Capability | Scenario group | Test file |
|---|---|---|
| gedcom | unknown tag survives, BOM and CRLF fidelity | `tests/unit/gedcom/test_serialize.py`, `tests/unit/gedcom/test_writer.py`, `tests/unit/gedcom/test_tokenizer.py` |
| gedcom | import-export-import identical | `tests/integration/test_export_round_trip.py` |
| gedcom | re-import writes nothing, changed export updates in place | `tests/integration/test_import.py`, `tests/integration/test_export_round_trip.py` |
| gedcom | married name searchable | `tests/integration/test_import.py` |
| gedcom | inline source becomes a source, repeated citation reuses | `tests/integration/test_import.py` |
| gedcom | skipped record named, report and exit code | `tests/integration/test_import_command.py`, `tests/unit/gedcom/test_gaps.py`, `tests/unit/gedcom/test_repair.py` |
| gedcom | dry run writes nothing, abort rolls back, guarded repository writes | `tests/integration/test_import.py`, `tests/integration/test_import_repositories.py` |
| gedcom | 30k import inside the minute, progress | `tests/integration/test_perf_budgets.py`, `tests/integration/test_import_progress.py` |
| capture-manual | identical bytes are one object, MIME guess | `tests/integration/test_media_library.py` |
| capture-manual | typed fact becomes source, extract and conclusion | `tests/integration/test_capture_evidence.py` |
| capture-manual | unknown person writes nothing, refused capture leaves nothing | `tests/integration/test_capture_evidence.py`, `tests/integration/test_media_library.py` |
| transcription-extraction | confidence bands | `tests/unit/ai/test_transcription.py` |
| transcription-extraction | proposal-only landing, page and prompt kept | `tests/integration/test_review_intake.py` |
| transcription-extraction | model cannot decide, decided once, accepting reaches the tree | `tests/integration/test_review_queue.py`, `tests/integration/test_review_api.py`, `tests/integration/test_review_cli.py` |
| transcription-extraction | lineage suggestion not acceptable as fact | `tests/integration/test_review_queue.py`, `tests/integration/test_review_intake.py` |
| transcription-extraction | recorded transcription budget | `tests/integration/test_ai_recorded_fixtures.py` |

## 3. Follow-up (not this change)

- Batch 4: `privacy-export`, `reports`, `app-shell-ui`.
- Batch 5: `archive-connectors`, `identity-resolution`, `graphrag-retrieval`, `research-planner`.
- Batch 6: `fan-analysis`, `migration-analysis`, `mcp-server`.
- Final batch: retire `SPEC.md` and `CAPABILITY-MAP.md` once every SPEC section has a capability home.
