# Proposal

## Why

Document intake is currently one file at a time and usually requires the user to pick the target person first. Scanned JPG/PNG certificates and IDs contain useful birth/death/marriage facts, but extracting them and turning them into reviewable tree updates is slow and easy to miss.

## What Changes

- Add a web-panel bulk folder import flow for JPG/PNG files (recursive scan).
- Store raw files locally in the workspace media store and keep OCR/transcription text and run manifests as evidence.
- Run local vision transcription using the existing local vision backend (no third-party AI/OCR service).
- Support two modes:
  - **Select a person:** create fact proposals only for the selected existing person.
  - **Match existing people only:** match extracted facts to existing people with strict rules (no new person creation).
- Apply Mode B matching rules: confident = normalized full name + birth year (±1 year); ambiguous = top 2 candidates match name and one corroborator (place or date) with no decisive difference -> two uncertain proposals linked for review; no match -> unmatched in batch report only.
- Auto-reject the sibling uncertain proposal when one sibling is accepted (audited).
- Create review proposals for birth/death/marriage dates+years when evidenced; no direct tree writes.
- Add batch run manifest/progress/idempotency (DB source of truth + exportable report). Duplicate key: file hash + mode + target person.
- Defer: relationship proposals, PDF import, new person creation, CLI surface, OCRia/Tesseract fallback, web research automation.

## Capabilities

### New Capabilities
- `bulk-document-intake`: Import a local JPG/PNG folder, extract evidenced birth/death/marriage facts with local vision transcription, and create reviewable proposals for existing people (selected-person or strict existing-person matching) without direct tree writes.

### Modified Capabilities
- None.

## Impact

- Web UI: new Bulk Document Intake panel/flow and batch report view (view details).
- API/app layer: batch import service/endpoints, manifest/report handling, workspace-correct media wiring.
- Domain/storage: additive `proposed_evidence` fields/migration for batch/group/match metadata and unmatched handling rules; review queue sibling auto-reject behavior.
- AI/transcription: reuse existing local vision transcription path; no new external providers.
- Tests: matcher rules, migration/repo mapping, queue sibling resolution, idempotent rerun, workspace media path, web/API flow.
