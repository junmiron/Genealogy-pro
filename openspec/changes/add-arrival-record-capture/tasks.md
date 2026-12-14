# Tasks

## 1. Samples and delimited parser

- [x] 1.1 Save the sample input from design.md as `tests/fixtures/arrivals/cemla.txt`, keeping the invented person, and verify the file has tab separators and the trailing tab
- [x] 1.2 Write failing tests for tab, semicolon and comma tables, split surname columns, unknown columns, the CEMLA sample (page text, heading destination present and absent, trailing tab, departure port, birth place, a partial result count) and prose input, then add the parser in `review/arrivals.py`; verify with `uv run pytest tests/unit/test_arrivals.py`

## 2. Model extraction

- [x] 2.1 Add `ai/arrivals.py` with its own prompt and hash, with tests for a borrowed value, a heading value, an empty destination, a two-digit age and a truncated answer; verify with `uv run pytest tests/unit/ai` and that `EXTRACTION_PROMPT_HASH` is unchanged
- [x] 2.2 Verify `uv run pytest tests/unit/test_layering.py` passes

## 3. Row selection and proposals

- [x] 3.1 Add row matching and proposal building in `review/arrivals.py`, with one test for each scenario under the last two requirements of the transcription-extraction delta, including that `parse_date` reads the stored date; verify with `uv run pytest tests/unit/test_arrivals.py tests/integration/test_review_intake.py`
- [x] 3.2 Test that accepting an arrival proposal writes a scored migration claim, and that accepting one uncertain row leaves the other pending

## 4. Web upload and CLI

- [x] 4.1 Route the arrival types in `app/document_intake.py` around the year-only extractor and set the source type; verify with tests using the sample "Born 1884 in Pontevedra. Arrived Buenos Aires 1903 aboard the Cap Roca" (with a recorded or stub model) and a table from 1.1 (with no model)
- [x] 4.2 Accept pasted text without a file and return rows and reasons from `/api/intake/document`; verify with route tests for pasted text, a PDF, no person and no match
- [x] 4.3 Use the same corridor in `app/transcribe_commands.py`; verify with a CLI test that a birth year on the page creates no second proposal

## 5. Screens

- [x] 5.1 Let the upload panel submit pasted text alone for arrival types and show rows and reasons, with a hint to paste a results table from its page heading down rather than upload a screenshot; verify with `npm --prefix web test`
- [x] 5.2 Add match status and reason to the review response and the proposal card, and keep the extract's line breaks and tabs on the card; verify with a route test and a `proposal-card.test.tsx` case

## 6. Integration check

- [x] 6.1 Run `uv run python scripts/gate.py --full --frontend`, `openspec validate add-arrival-record-capture --strict` and `python scripts/check_workspace.py`, and report each exit code and pass count
