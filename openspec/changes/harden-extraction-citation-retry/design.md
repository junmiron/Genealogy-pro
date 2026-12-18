# Design

## Context

`extract_record` in [`src/genealogy_pro/ai/extraction.py`](../../../src/genealogy_pro/ai/extraction.py) sends one request, refuses a cut-off answer, parses the JSON, and validates every value against the citation package and its quote against the transcript (`validate_field`). A refused value raises `FabricatedCitationError`, and the corridor turns it into a whole-page refusal with nothing queued. Recorded model fixtures key requests by payload hash, so the base prompt must not change.

The observed refusal on `tests/fixtures/llm/strata-page.jpg`: the transcript splits a surname across lines (`Станке` / `вичъ`) and the model extracted `Викентій Станкевичъ`, a name assembled across that break and across intervening text. The guard is right to refuse it; the model was never told which value failed.

## Goals / Non-Goals

**Goals:** give the model one chance to correct a fabricated citation without weakening the guard; keep the first request byte-identical; bound the extra cost to one call.

**Non-Goals:** changing `_PROMPT` or `EXTRACTION_PROMPT_HASH`; changing `validate_field`; retrying protocol errors; extraction sectioning; splitting names into given name and surname fields.

## Decisions

- **Retry only `FabricatedCitationError`.** A malformed answer (non-JSON, unknown field group, missing `fields`) or a cut-off answer is not correctable by feedback, and a retry at the same ceiling would truncate the same way.
- **No assistant turn in the retry.** The invalid answer can be large, and the refusal message already names the offending values. The retry is the original user message plus one user message carrying the refusal and the contiguous-span rule.
- **Same model, same budget.** The retry is not a different request shape; only the conversation grows.
- **The second refusal keeps the first.** The raised error carries the second reason and the first reason, chained from the second, so the operator sees both.
- **The guard judges both answers identically.** Nothing about acceptance changes.

## Risks / Trade-offs

- **The retry may still fail.** Then the page is refused as before and one extra extraction call was spent; the live acceptance run records the outcome.
- **The retry may answer differently but still invalidly.** The same guard refuses it; no partial record is queued.
- **The retry prompt adds tokens.** It is bounded by the refusal text, not the invalid answer.

## Migration Plan

No schema, data or fixture migration: the first request is unchanged, so recorded fixtures still match. Rollback is reverting the retry in `extraction.py` and its tests.

## Detailed Implementation Plan

**Target files:** `src/genealogy_pro/ai/extraction.py`, `tests/unit/ai/test_extraction.py`.

1. In `src/genealogy_pro/ai/extraction.py`, add a frozen `_ExtractionRun` dataclass (model, transcript, package, budget) and split the single attempt into `_extract_once(client, messages, run)`. `extract_record` builds `messages` and the run, calls `_extract_once`, and on `FabricatedCitationError` appends `_RETRY_FEEDBACK` formatted with the refusal reason and calls once more; a second `FabricatedCitationError` is re-raised with both reasons. Keep `_PROMPT` and `EXTRACTION_PROMPT_HASH` untouched.
2. In `tests/unit/ai/test_extraction.py`, add a `ScriptedTransport` and three cases: an invalid first answer then a valid one (two calls; the retry message names the refused value and `one contiguous span`); an invalid answer twice (raises, message contains `refused again after one retry`, two calls); a cut-off answer (one call, no retry).
3. Verify: `uv run pytest tests/unit/ai/test_extraction.py` exits 0; `uv run python scripts/gate.py --slice ai` exits 0; `openspec validate harden-extraction-citation-retry --strict` exits 0.
