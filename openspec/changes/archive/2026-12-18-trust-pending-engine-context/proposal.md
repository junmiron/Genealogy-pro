# Proposal

## Why

Preflight applies the `ctx.length` that `/api/engine` reports to every listed model and ignores what `/v1/models` states. The recorded Strata answer (`tests/fixtures/llm/strata.json`) shows that entry carries `applies: "Next model load"` while the same answer reports `engine.running: false`. The number can therefore be an app setting that has not been loaded yet, and larger than the window the loaded instance really has.

If it is larger, the token budget gets too big a `response_reserve` and `prompt_tokens`, and a prompt sized from it can be silently truncated by the server. That is the failure `add-server-reported-context` fixed in the opposite direction, where a server-stated context was ignored.

## What Changes

- The engine's `ctx.length` is trusted over the listing only when the engine answer says `engine.running` is `true`.
- When the engine is not confirmed running, a runtime window stated by the listing (`meta.n_ctx`) is used. Otherwise the smaller of the engine value and the listing's `context_length` is used, so the budget is never larger than any stated value.
- When the engine value is the only stated number and is unconfirmed, it is still used, with a note saying it is unconfirmed.
- The note lists the source of each model's context whenever the engine value was not trusted outright.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `model-bridge`: the requirement that `/api/engine` always takes precedence over the listing is narrowed to a running engine.

## Impact

- Code: `src/genealogy_pro/ai/strata.py` (`_context_from_engine` callers and `preflight`).
- Tests: `tests/unit/ai/test_strata.py`, and the stubs in `tests/integration/test_ai_draft_cli.py` and `tests/integration/test_ai_transcribe_cli.py` if they assert precedence.
- No new dependencies, no schema change, no change to the budget formulas.
