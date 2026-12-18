# Tasks

## 1. Read the engine state

- [x] 1.1 Return `ctx.length` together with whether `engine.running` is the boolean `true` from the engine reader; verify with parametrised tests for `true`, `false`, a missing flag, a string `"true"` and a missing `engine` section.
  - 2026-12-18: `_engine_is_running` reads `engine.running is True`; `test_a_running_engine_is_a_typed_statement` covers all five cases.

## 2. Choose the context per model

- [x] 2.1 Apply the precedence in `preflight` per listed model; verify one test per scenario in the `model-bridge` delta using the Strata test stub.
  - 2026-12-18: `_choose_context`; `test_a_pending_engine_context_is_not_trusted_over_the_listing` covers engine-above-listing, engine-below-listing, runtime-window and no-running-flag; `test_the_engine_context_wins_over_the_listing` covers a running engine.
- [x] 2.2 Name the source of each context in the note when the engine value was not trusted outright; verify the note text in the pending-only and smaller-value cases.
  - 2026-12-18: notes `meta.n_ctx`, `the smaller of /api/engine and context_length` and `unconfirmed /api/engine`; asserted in the parametrised test and `test_an_engine_only_value_that_is_pending_is_reported_as_unconfirmed`.
- [x] 2.3 Update any existing test or integration stub that relied on unconditional engine precedence; verify the transcribe and draft CLI stubs still pass.
  - 2026-12-18: `_StrataStub`'s default engine now states `running: true`; the precedence test sets it explicitly. `tests/integration/test_ai_draft_cli.py`, `test_ai_transcribe_cli.py`, `test_ai_status_api.py` and `test_ai_recorded_fixtures.py` exit 0.
- [x] 2.4 Verify the recorded fixture: feed `tests/fixtures/llm/strata.json`'s engine answer (`running: false`, `128K`) with a listing stating 32768 and check the model reports 32768.
  - 2026-12-18: `test_the_recorded_engine_answer_is_pending_so_the_listing_wins` reads the fixture's `/api/engine` call and asserts 32768.

## 3. Check against a real server

- [x] 3.1 (closed as deprecated) On a live Strata with a model loaded, record what `engine.running` reports and whether `ctx.length` matches the window the server enforces; report the answer in the change and, if `running` is `false` while serving, record that in design.md as a follow-up.
  - 2026-12-18: closed without running, deprecated by the generic OpenAI-compatible backend (`add-openai-compatible-backend`): that backend reads the context from the model listing and never asks `/api/engine`, so the check no longer gates the supported path. It would still matter only for a researcher using the `strata` backend against a real Strata app.
  - 2026-12-18: not run. No live Strata is available in this environment; the local gateway is not Strata and has no `/api/engine`. The design's Open Question stays open.

## 4. Verification

- [x] 4.1 Run `uv run python scripts/gate.py --full` and `openspec validate trust-pending-engine-context --strict`; report commands, exit codes and counts.
  - 2026-12-18: `uv run python scripts/gate.py --full` exit 0, GREEN, 349.7s: 2887 passed, every branch tier OK (overall 3593/3942 branches, 91.15%; 94.91% lines), changelog gate 0 unsupported claims (`.scratch/reports/test/gate_full_trust_engine_final.txt`, record `20261218T130028Z.json`). `openspec validate trust-pending-engine-context --strict` exit 0, change is valid.

## Workflow follow-up

- Archive with the OpenSpec archive command after the gate passes.
