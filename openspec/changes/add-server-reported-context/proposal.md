# Proposal

## Why

A real end-to-end run against the local basalt gateway (`Qwen4-35B-A3B`) failed during
page extraction even though the server reports a 262144-token context. Strata preflight
only asks `/api/engine` for context; that gateway returns 404, so the budget fell back to
the 8192-token default and capped the extraction reply at 2048 tokens. A reasoning model
spends most of those tokens on hidden reasoning and is cut off before the JSON answer
finishes, so the page cannot be queued. The server already states its context length in
`/v1/models`; the bridge was ignoring a fact the server reported.

## What Changes

- Strata preflight reads an explicit context length from each `/v1/models` entry
  (`meta.n_ctx`, or `context_length`) and uses it when `/api/engine` does not report one.
- `/api/engine` remains authoritative when it states a number; a listing field is only a
  fallback, never a guess when absent.
- The preflight note distinguishes unknown context from context read from the model list.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-bridge`: preflight reports the loaded model's context length from an explicit
  field in `/v1/models` when the engine endpoint does not supply one.

## Impact

- `src/genealogy_pro/ai/strata.py`: listing parser and preflight context resolution.
- `tests/unit/ai/test_strata.py` and integration preflight tests: new fallback cases.
- No new dependency, schema, or API route.
