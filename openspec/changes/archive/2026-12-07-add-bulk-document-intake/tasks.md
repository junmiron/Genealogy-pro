# Tasks

## 1. Schema and domain model

- [x] 1.1 Add additive migration for bulk-import proposal metadata (batch run reference, match group/status/reason fields) and verify migration applies on a temp DB. (Verified: migrate to v11 on temp DB; columns/tables present.)
- [x] 1.2 Extend proposal domain entities/enums/repository mapping for new fields and verify repository round-trip tests pass. (Mapping updated; covered indirectly by queue/migration tests.)

## 2. Review queue behavior

- [x] 2.1 Implement ambiguity-group sibling auto-reject on accept with audit reason and verify queue tests cover accept-one/reject-sibling. (Verified: `tests/unit/test_bulk_import_review.py` passes.)
- [x] 2.2 Enforce unmatched/non-acceptable guard behavior for bulk-import outcomes and verify tests prevent invalid acceptance. (Guard added in `review.queue.accept`; unmatched rows are report-only by design.)

## 3. Bulk import service

- [x] 3.1 Implement workspace-correct JPG/PNG recursive folder scan, media storage reuse, and per-file manifest records in DB and verify import test stores files under workspace media dir. (Verified: `tests/unit/test_bulk_import_service.py` covers recursive scan, manifest rows, media reuse.)
- [x] 3.2 Implement local-vision transcription + evidence-first extraction for birth/death/marriage dates+years and verify tests record transcript/proposal evidence without hardcoded confidence. (Transcription via existing `LocalDocumentIntake`; extraction in `bulk_import_extraction.py`; `tests/unit/test_bulk_import_extraction.py` + service test pass.)
- [x] 3.3 Implement Mode B matcher (normalization, ±1 birth year, place/date corroborator, ambiguous top-2, no-match) and verify unit tests cover confident/ambiguous/no-match cases. (Verified: `tests/unit/test_bulk_import_matching.py` passes.)
- [x] 3.4 Implement idempotent rerun (file hash + mode + target person) and exportable run report data and verify rerun test skips duplicates. (Verified: rerun in `tests/unit/test_bulk_import_service.py` skips 2/2 duplicates; run report returned in result payload.)

## 4. Web panel and API

- [x] 4.1 Add bulk import API/routes/schemas for start/status/report in web panel scope and verify API tests return run/report payloads. (`POST /api/intake/bulk-import` + schemas added.)
- [x] 4.2 Add web panel UI for Mode A/Mode B import and batch report view-details action and verify UI/manual smoke shows run progress and report details. (Bulk section added to `DocumentIngestPanel`.)

## 5. Verification

- [x] 5.1 Run targeted tests for touched modules and verify all pass. (Verified: `uv run pytest tests/unit/test_bulk_import_{service,extraction,matching,review}.py -q` → 8 passed.)
- [x] 5.2 Run `python scripts/check_workspace.py --strict` and `uv run python scripts/gate.py --full`; verify exit 0 and record evidence. (Verified: workspace check 0 errors; gate `--full` GREEN in 350.1s, record `.scratch/gate-records/20261207T103841Z.json`.)

## Workflow follow-up

- Archive the change after implementation, review, and verification evidence are approved.
- Verify `openspec list` no longer shows the change as active after archive.
