# Proposal

## Why

One assembled name loses the whole page. On the handwritten fixture the extraction model joined a given name to a surname across intervening text and across a line break, the citation guard refused the value as absent from the package, and nothing was queued. The guard is right: the transcript never states that name as one span. But the model gets no chance to correct an answer it could quote exactly, so a single bad value discards an otherwise useful page.

## What Changes

- When extraction is refused for a fabricated citation, `extract_record` retries once, sending the offending values and the contiguous-span rule back to the model. The first request is unchanged.
- A second refusal raises the same error as today, with the retry noted.
- The guard and the accepted-value rule are unchanged: no value is accepted that the transcript does not contain contiguously, and no partial record is queued.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-bridge`: a refused extraction is retried once with the refusal as feedback before the page is refused.

## Impact

- `src/genealogy_pro/ai/extraction.py`: retry loop and feedback text; the base prompt and its hash are unchanged.
- `tests/unit/ai/test_extraction.py`: retry cases.
- No new dependency, schema or route. A refused page can cost two extraction calls instead of one.
