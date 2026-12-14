# Proposal

## Why

Research leads end at a website, and an arrival record brought back from one is lost. The web upload's extractor handles only birth, death and marriage years, `gpro ai transcribe` drops the dates of `immigration_record` as untyped, and the upload form's `immigration_manifest` type matches no region pack and no migration-analysis source type. This blocks the Galicia to Argentina corridor and any later interactive results table.

## What Changes

- Read arrival records row by row: name, age, origin, ship, arrival date and destination (the fields the AR pack declares), plus birth place and departure port, which CEMLA lists.
- Warn when the pasted page says it has more results than the rows submitted.
- Parse delimited text with a header row (a copied results table or a CSV export) with no model server.
- Use a model for free text and images, with every value checked against the transcript.
- Turn the rows that belong to the selected person into pending `migration` proposals. Never propose other passengers for that person.
- Accept pasted text without a file for arrival record types.
- Report what was read and what was not proposed, with a reason, in the upload response and screen.
- Show a proposal's match status and reason in the review queue.
- Route `immigration_record`, `passenger_manifest` and `immigration_manifest` through this path in both the web upload and `gpro ai transcribe`.

Out of scope:

- The interactive results table on research leads, and A2UI
- New archive connectors or any automated retrieval from websites
- Reading PDF or HTML files
- Structured storage of ship, age and origin (no database migration)
- The year-only extractor used for birth, death and marriage uploads

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `transcription-extraction`: adds row-level extraction of arrival records and the rules for which rows become proposals.
- `app-shell-ui`: adds arrival record intake from an upload or pasted text, and visible match reasons in review.

## Impact

- New: `ai/arrivals.py` (model extraction), `review/arrivals.py` (delimited parser, row selection, proposals)
- Changed: `app/document_intake.py`, `app/transcribe_commands.py`, `app/routes/document_intake.py`, `app/routes/review.py`, `app/schemas.py`
- Changed: `web/src/components/document-ingest-panel.tsx`, `web/src/components/proposal-card.tsx`, `web/src/lib/api.ts`
- API: additive response fields only
- No new dependencies and no database migration
