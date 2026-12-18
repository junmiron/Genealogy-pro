# Tasks

## 1. Corrective retry

- [x] 1.1 Split the extraction attempt into `_extract_once` with an `_ExtractionRun`, and retry once on `FabricatedCitationError` with the refusal as feedback; a second refusal keeps both reasons.
  - 2026-12-18: implemented in `src/genealogy_pro/ai/extraction.py`; `_PROMPT` and `EXTRACTION_PROMPT_HASH` unchanged.
- [x] 1.2 Unit tests: invalid then valid, invalid twice, cut-off answer not retried.
  - 2026-12-18: `uv run pytest tests/unit/ai/test_extraction.py -q` exit 0, 37 passed.

## 2. Verification

- [x] 2.1 Run the AI gate slice and validate the change.
  - 2026-12-18: `uv run python scripts/gate.py --slice ai` exit 0, GREEN, 277 backend AI tests passed; `openspec validate harden-extraction-citation-retry --strict` exit 0, change is valid.
- [x] 2.2 Live check against the local gateway (`http://127.0.0.1:8080/v1`, `Qwen4-35B-A3B`).
  - 2026-12-18: `uv run scripts/live_acceptance_demo.py strata tests/fixtures/llm/strata-page.jpg` completed the corridor: the retry corrected the refused extraction, a proposal was queued and accepted, and the chain reported `Verdict: not proven`. Output in `.scratch/reports/test/live_acceptance_demo_retry.txt`.
