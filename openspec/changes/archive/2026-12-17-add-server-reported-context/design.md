# Design: Strata preflight reads server-reported context

## Context

Genealogy Pro calls local OpenAI-compatible model servers through the model bridge in `src/genealogy_pro/ai/` (capability `model-bridge`, see [`proposal.md`](proposal.md)). The Strata backend is [`src/genealogy_pro/ai/strata.py`](../../../../src/genealogy_pro/ai/strata.py); LM Studio is the separate backend in [`src/genealogy_pro/ai/lmstudio.py`](../../../../src/genealogy_pro/ai/lmstudio.py). `strata.preflight(base_url)` returns a `Preflight` value holding `ModelCapabilities` entries (a dataclass in `lmstudio.py`: model id, loaded flag, context length, vision flag, embeddings flag), a `note` string or `None`, and `available`, `reason` and `guidance` fields (set when the server is unreachable). `gpro ai preflight` prints each entry and the note.

Today `strata.preflight` answers four questions:

- `/v1/models` for the loaded model list; `_models_from_listing` turns each entry into a `ModelCapabilities` with `loaded=True` and `context_length=None`;
- `/api/engine` for the configured context length; `_context_from_engine` reads the `ctx.length` entry in its `expert` list and accepts integers or strings such as `128K`;
- the loaded model itself for vision, by sending a 1x1 probe image and checking that the answer contains "red";
- `/v1/embeddings` for embeddings, by asking for one embedding.

The requirement "Preflight reports what the loaded server can actually do" in [`openspec/specs/model-bridge/spec.md`](../../../specs/model-bridge/spec.md) requires preflight to report the model's context length and forbids describing a capability-blind server as vision-capable. The module docstring in `strata.py` states the reporting rule: a capability is reported when the server demonstrated it, and a field the server never wrote is not a report.

`gpro ai transcribe` runs the corridor, the pipeline in [`src/genealogy_pro/app/transcribe_commands.py`](../../../../src/genealogy_pro/app/transcribe_commands.py) that reads one photographed record page image (`ImagePage`) and queues proposed evidence for human review. One page takes one `transcribe_page` call ([`src/genealogy_pro/ai/transcription.py`](../../../../src/genealogy_pro/ai/transcription.py)) that loops up to `MAX_TRANSCRIPTION_PASSES = 8` times over `transcribe_image`, each pass reading the image into text segments, followed by one `extract_record` call ([`src/genealogy_pro/ai/extraction.py`](../../../../src/genealogy_pro/ai/extraction.py)) that turns the transcript into a structured record (immigration/arrival record types use a separate arrival extractor instead). All calls share one `TokenBudget` from `transcription_budget(context_length)`, which computes `response_reserve = min((context_length or DEFAULT_CONTEXT_TOKENS) // 4, MAX_TRANSCRIPTION_TOKENS)` (where `DEFAULT_CONTEXT_TOKENS = 8192` and `MAX_TRANSCRIPTION_TOKENS = 8192`) and passes it to `budget_from_context`; that function (`lmstudio.py`) sets `context_total` to `DEFAULT_CONTEXT_TOKENS` when the context is `None` else the context, keeps the given `response_reserve`, and sets `prompt_tokens = context_total - response_reserve`; `ChatClient.chat` sends `max_tokens = budget.response_reserve`. The context length is the model's total token window, the response reserve is the `max_tokens` ceiling for each reply, and `MAX_TRANSCRIPTION_TOKENS` caps that ceiling. When an extraction reply stops with `finish_reason == "length"`, `extract_record` raises `AiProtocolError` and the corridor writes nothing to the review queue, so a cut-off extraction never becomes a partial record.

## Problem Statement

An end-to-end test ran against a local basalt gateway: an OpenAI-compatible server at `http://127.0.0.1:8080/v1` (set through `GPRO_STRATA_BASE_URL`) serving one reasoning model, `Qwen4-35B-A3B`. The gateway has neither `/api/engine` nor LM Studio's `/api/v0/models` (both return 404). Its `/v1/models` entry reports `meta: {"n_ctx": 262144}` and `context_length: 262144`. In the observed run the server returned hidden `reasoning_content` and counted those tokens inside `max_tokens` and `completion_tokens`.

With `/api/engine` returning 404, preflight reports context `None`; `transcription_budget(None)` gives `context_total = 8192` and `response_reserve = min(8192 // 4, 8192) = 2048`. In one observed run against that gateway (log `.scratch/reports/test/live_debug.txt`, an ephemeral run log; the figures are quoted here) on the fixture page `.scratch/handwritten_baptism_1905.jpg`, the transcription call finished with `finish_reason: "stop"` at 1516 completion tokens (493 reasoning tokens), then the extraction call spent 1536 reasoning tokens and reached the 2048 ceiling with `finish_reason: "length"` before its JSON finished. `extract_record` raised `AiProtocolError` and the review queue stayed empty. With context 262144 the same formula gives `response_reserve = min(262144 // 4, 8192) = 8192`.

The 8192 ceiling is not guaranteed to be enough: the recorded Strata extraction fixture [`tests/fixtures/llm/strata.json`](../../../../tests/fixtures/llm/strata.json) reports 6622 completion tokens at 8192, and one recorded transcription pass hit `finish_reason: "length"` at 8192. The success criterion for the corridor is the live demo queuing a proposal with an 8192-token response ceiling. If it still refuses the page, the context-source bug is fixed but the corridor failure is not, and the remaining cause (the ceiling or the citation guard) is recorded as a separate change.

## Goals / Non-Goals

### Goals

- Report a context length from a `/v1/models` entry when `/api/engine` is unreachable or carries no valid `ctx.length`, using only a positive non-boolean integer stated by the server.
- Keep the reporting rule from the requirement in `openspec/specs/model-bridge/spec.md`: no capability is guessed when no source states it.
- Size `transcription_budget` from the reported context, and record the live acceptance run's outcome as the check that the corridor completes.

### Non-Goals

- Changing `DEFAULT_CONTEXT_TOKENS`, `MAX_TRANSCRIPTION_TOKENS`, or the budget formula.
- Adding a `reasoning_effort` request field.
- Inferring vision or embeddings from `/v1/models` fields.
- Adding a generic OpenAI-compatible backend.
- Adding extraction sectioning or retrying extraction in smaller pieces.

## Proposed Architecture

- `strata._context_from_engine` parses `/api/engine`'s `ctx.length` as today and remains the preferred context source when it states a positive integer.
- A new helper `_context_from_listing_entry(entry)` in `strata.py` reads one listing entry's stated context: `meta.n_ctx` first (the loaded runtime window), then `context_length` (which may be the model maximum), accepting only a positive non-boolean integer.
- `_models_from_listing` sets each entry's `ModelCapabilities.context_length` from that helper instead of `None`.
- `strata.preflight` resolves the engine context; if it is a positive integer, it applies to every listed model. Otherwise each model keeps its listing context. The function sets `Preflight.models` and `Preflight.note` from the result; the existing vision probe and embedding probe are unchanged.
- Callers already consume `ModelCapabilities.context_length`: `transcribe_commands.py` passes the probed model's capabilities (`vision`, a `ModelCapabilities`, so `vision.context_length` in `_read_one_page`) to `transcription_budget`, `document_intake.py` and `draft_commands.py` pass it to `transcription_budget`/`drafting_budget` (`drafting_budget` sizes a draft reply from the same context), the status route (`GET /api/ai/status`) and `gpro ai preflight` display it. No request schema or route changes.

Data flow: `/v1/models` JSON → `_models_from_listing` → per-entry context from `meta.n_ctx` or `context_length` → engine override if `/api/engine` states `ctx.length` → `Preflight.models[].context_length` → `transcription_budget` → `response_reserve = min(context // 4, 8192)` → `ChatClient.chat` `max_tokens`.

The server's `/v1/models` entries are treated as loaded models, which is the existing `_models_from_listing` assumption; this change does not alter it. Assumption about Strata: it serves one loaded model, so `/api/engine`'s context describes the instance behind every listing entry and overrides the listing value when present, preserving current behavior (a pending engine setting is the recorded risk below; when the engine and the listing disagree, the engine value is used). A multi-model gateway would get the engine value on every entry; only the listing fallback is per entry. `_context_from_engine` returns only a positive `int` or `None`, so checking `is not None` is the same as checking for a positive integer.

## Decisions

- **Read explicit listing fields only; prefer `meta.n_ctx`.** Assumption: `meta.n_ctx` names the loaded runtime context in llama.cpp-style listings, while `context_length` is commonly the model maximum; the observed gateway reports both equal (262144), so its payload cannot distinguish them. When both are present, `meta.n_ctx` wins, then `context_length`. Only a positive non-boolean integer is accepted. Digit-only strings are rejected deliberately, unlike the `/api/engine` parser for human settings such as `128K`, because listing values come from server JSON and no observed gateway writes strings there.
- **Per-model context on `ModelCapabilities`.** `_models_from_listing` stores each entry's context on its `ModelCapabilities`, the field the CLI, status route and corridor already read.
- **`/api/engine` remains authoritative when it states a number.** Resolve `_context_from_engine` first; if it returns a positive integer, use it for the loaded model list. If it returns `None` — whether the request failed or answered without a valid `ctx.length` — use each entry's listing context.
- **Budget formula is unchanged.** Reporting the value from preflight is the fix; no other call site changes.
- **Report the source of `Preflight.note`.** `Preflight.note` is the optional string `gpro ai preflight` prints under the model entries. When `/api/engine` supplies no context, the note names the reason (`/api/engine unreachable ({error})` or `/api/engine reported no usable ctx.length`) and says whether context was read from `/v1/models` or is unknown; an entry without one prints `context unknown` on its model line. When `/api/engine` supplies the context, no context note is added.

## Alternatives Considered

- **A generic OpenAI-compatible backend in `ai/backends.py`.** Rejected: adding a backend changes registry rows, backend selection and all AI routes for a behavior Strata's existing `/v1/models` probe can supply; the scope is one fallback field.
- **Add a `reasoning_effort` request parameter.** Rejected: the field is not portable across OpenAI-compatible servers, existing fixture keys hash the request payload, and the spec does not define reasoning controls; disabling reasoning would change answer quality to work around an ignored context value.
- **Raise `MAX_TRANSCRIPTION_TOKENS` or `DEFAULT_CONTEXT_TOKENS`.** Rejected: both are global constants that affect every model and server; the root problem is that a server-stated context is ignored.
- **Trust any context-looking key or accept numeric strings.** Rejected: listing JSON is untrusted server input; a strict positive integer prevents a malformed value from becoming a budget.
- **Prefer `context_length` over `meta.n_ctx`.** Rejected: `context_length` can describe the model maximum rather than the loaded runtime window, which is what the budget must respect.
- **Prefer the listing over `/api/engine`.** Rejected: on Strata the engine endpoint is the configured value, `tests/unit/ai/test_strata.py::test_a_loaded_model_is_reported_with_the_context_the_engine_configured` keeps the engine-only path working, and the new `test_the_engine_context_wins_over_the_listing` covers the case where both state a value.
- **Add extraction sectioning or smaller-page retries.** Rejected for this change: it needs a transcript-splitting design; the fallback remains an explicit whole-page refusal.

## Risks / Mitigations

- **Risk:** a listing overstates the window (for example reports the model maximum), so `prompt_tokens` is larger than the loaded instance supports and a caller builds a prompt that the server rejects or truncates. **Mitigation:** prefer `meta.n_ctx`; use the listing only when `/api/engine` is unavailable or silent; the extraction prompt is the citation (which itself embeds the transcript) plus the transcript, so at 8 passes it can reach roughly 130k tokens and fits the observed 262144 window, though a mid-size window can still be too small for it; a server that silently truncates an oversized prompt while the answer still stops normally is a residual risk, recorded rather than assumed away; the response ceiling remains capped at `MAX_TRANSCRIPTION_TOKENS = 8192`.
- **Risk:** a listing understates the window (for example 256 tokens), so `budget_from_context` raises `AiRequestError` because `prompt_tokens` falls below `_MIN_PROMPT_TOKENS = 256`, whereas context `None` previously used the 8192 default. Any listing from 341 to 8191 lowers `response_reserve` below the old 2048 without an error (4096 gives 1024), which can make an extraction cut-off more likely; listings above 8192 raise it up to the 8192 cap, which is the intended gain. **Mitigation:** the error is explicit and the server statement is followed; following the stated window is deliberate, the acceptance run records the outcome, and the operator can supply `/api/engine` or use a model with a larger window; no silent fallback to a guessed value.
- **Risk:** a model's reasoning still exceeds the 8192-token response ceiling, so `extract_record` refuses the page whole and the queue stays empty. **Mitigation:** the refusal is explicit and the acceptance run records whether the live demo queues a proposal; a remaining cause is a separate change.
- **Risk:** a gateway lists catalog entries rather than loaded models, so context is reported for an entry that is not loaded. **Mitigation:** the bridge already treats every `/v1/models` entry as loaded; this change adds no new assumption, and gateways following the loaded-list convention are covered.
- **Risk:** `/api/engine`'s `ctx.length` is an engine setting that may apply only on the next model load (the recorded Strata answer carries `applies: Next model load` and `engine.running: false`), so it can describe a window the loaded instance does not have. **Mitigation:** it stays the preferred source because it is the app-configured value, the listing is the fallback, and a stale engine value is recorded as a residual risk; verifying it against a running Strata instance is a separate task.
- **Risk:** a gateway adds a differently named context field. **Mitigation:** it is ignored and reported unknown; supporting new field names requires a later change.
- **Risk (security):** the helper parses untrusted local-server JSON. **Mitigation:** it accepts only a positive non-boolean integer, the value is used only in token-budget arithmetic and preflight display, and no request field, database write or new route is added.
- **Risk:** a server omits context from both endpoints. **Mitigation:** behavior is unchanged: `DEFAULT_CONTEXT_TOKENS = 8192` applies and the note reports the missing context.

## Migration Plan

No schema or data migration. Existing gateways whose `/v1/models` entries have no context fields behave as before. Gateways that state context in `/v1/models` while lacking a valid `/api/engine` context now show that number: `gpro ai preflight` prints it where it printed "context unknown", and `GET /api/ai/status` returns a number instead of `null` (the panel previously rendered "context not reported"). Rollback is reverting the edits in `strata.py`, `tests/unit/ai/test_strata.py` and `tests/integration/test_ai_off_surfaces.py`.

## Detailed Implementation Plan

Status: the code and tests below are already implemented in the working tree as of 2026-12-17, so steps 1-5 are the specification of the landed code and are read as verification: read the named lines, confirm the behavior, run the named tests. Covering tests: `test_a_listing_entry_states_its_context_or_says_nothing`, `test_the_listing_context_is_used_when_the_engine_cannot_state_one`, `test_the_listing_context_sizes_the_budget_when_the_engine_is_unreachable`, `test_an_engine_that_answers_without_a_context_falls_back_to_the_listing`, `test_the_engine_context_wins_over_the_listing`, `test_listing_context_is_kept_per_entry`, `test_a_smaller_listing_context_lowers_the_response_reserve`, `test_a_listing_context_that_is_not_a_positive_integer_is_not_a_context` (all in `tests/unit/ai/test_strata.py`) and `test_preflight_reads_context_the_listing_states_when_the_engine_is_silent` (`tests/integration/test_ai_off_surfaces.py`).

**Target files:**

- Modify `src/genealogy_pro/ai/strata.py`
- Modify `tests/unit/ai/test_strata.py`
- Modify `tests/integration/test_ai_off_surfaces.py`
- Modify `openspec/changes/archive/2026-12-17-add-server-reported-context/tasks.md`
- Create `.scratch/changes/add-server-reported-context/acceptance.md` (hand-written ephemeral scratch record, not part of the change)
- Generated output, never hand-edited: the rest of `.scratch/**` (coverage, gate records, caches, m1 acceptance databases, GEDCOM files and page PNGs, live acceptance DB/media) and `web/dist/` (built by `--browser`)

1. In `src/genealogy_pro/ai/strata.py`, add the helper and wire it in:

   ```python
   def _context_from_listing_entry(entry: dict[str, Any]) -> int | None:
   ```

   Read `meta = entry.get("meta")`; when `meta` is a dict and `meta.get("n_ctx")` is a positive non-boolean `int`, return it. Otherwise return `entry.get("context_length")` when that is a positive non-boolean `int`, else `None`. Pass `context_length=_context_from_listing_entry(entry)` in `_models_from_listing`, and express the "positive non-boolean int" rule once as a private `_positive_int(value) -> int | None` predicate used by the listing helper and by `_context_from_engine`'s integer branch, so an engine answer of `true` is not a one-token context. Update three docstrings: the module docstring to say `/v1/models` entries may state context through `meta.n_ctx` or `context_length` while `/api/engine` remains authoritative, `_models_from_listing`'s, which no longer truthfully says "no claimed capabilities", and `preflight`'s, which no longer truthfully says the model list says nothing about context.

2. In `strata.preflight` (locals `root`, `channel`, `listed`, `notes`; keyword parameter `timeout`; `AiError` and `OSError` are the errors the transport raises), replace the current `context` handling; `notes: list[str] = []` stays, and only the engine resolution, the context note and the constructed `context_length` change:

   - before the loop: set `engine_context: int | None = None` and `engine_reason: str | None = None`; in a `try`, assign `engine_context = _context_from_engine(channel.request("GET", f"{root}/api/engine", timeout=timeout))`; on `(AiError, OSError) as error`, leave `engine_context` at `None` and set `engine_reason = f"/api/engine unreachable ({error})"`; after the `try`, if `engine_context is None` and `engine_reason is None`, set `engine_reason = "/api/engine reported no usable ctx.length"`;
   - before the loop, when `engine_context is None`: if `any(m.context_length is not None for m in listed)`, append `f"context length read from /v1/models where stated; {engine_reason}"` to `notes`, else append `f"context length unknown: {engine_reason}"`; when `engine_context is not None`, add no context note; a context note, when added, precedes the vision and embedding notes;
   - in the loop, construct each `ModelCapabilities` with `context_length=engine_context if engine_context is not None else model.context_length`;
   - keep the existing vision note unchanged (the embeddings probe sets a boolean, not a note).

3. In `tests/unit/ai/test_strata.py`, extend the stub so listing entries can carry fields: add `listing_entries: ClassVar[list[dict[str, Any]] | None] = None`; in `do_GET` for `/v1/models`, serve `{"object": "list", "data": type(self).listing_entries}` when it is not `None`, else the current `[{"id": m, "object": "model"} for m in type(self).models]`. `models`, `engine` and `engine_unreachable` are pre-existing stub attributes, and existing tests that monkeypatch `models` are unchanged.

4. In `tests/unit/ai/test_strata.py`, add tests (import `_context_from_listing_entry` from `genealogy_pro.ai.strata` and `MAX_TRANSCRIPTION_TOKENS`, `transcription_budget` from `genealogy_pro.ai.transcription`; set stub attributes through `monkeypatch.setattr` as the existing tests do):

   - `_context_from_listing_entry`, parametrized: `{"meta": {"n_ctx": 131072}}` -> 131072; `{"context_length": 262144}` -> 262144; `{"meta": {"n_ctx": 65536}, "context_length": 262144}` -> 65536; `{"meta": {"n_ctx": "bad"}, "context_length": 262144}` -> 262144; `{"meta": {"n_ctx": True}, "context_length": 262144}` -> 262144; `{"meta": "not a dict", "context_length": 262144}` -> 262144; and `None` for `{"context_length": "128K"}`, `{"context_length": "262144"}`, `{"context_length": 128.0}`, `{"context_length": 0}`, `{"context_length": -1}`, `{"context_length": True}` and `{}`;
   - with `listing_entries = [{"id": "m", "meta": {"n_ctx": 131072}}]` and `engine_unreachable = True`: `result.models[0].context_length == 131072`, the note contains `context length read from /v1/models where stated` and `/api/engine unreachable`, and `transcription_budget(result.models[0].context_length).response_reserve == MAX_TRANSCRIPTION_TOKENS`;
   - with `listing_entries = [{"id": "m", "context_length": 262144}]` and `engine = {"expert": []}`: context 262144, the note contains `reported no usable ctx.length`, and `transcription_budget(result.models[0].context_length).response_reserve == MAX_TRANSCRIPTION_TOKENS`;
   - with `listing_entries = [{"id": "a", "context_length": 262144}, {"id": "b"}]` and `engine = {"expert": [{"id": "ctx.length", "value": 32768}]}`: both entries report 32768 and `"context length" not in (result.note or "")`;
   - with `listing_entries = [{"id": "a", "meta": {"n_ctx": 65536}}, {"id": "b"}]` and `engine_unreachable = True`: `a` reports 65536 and `b` reports `None`;
   - with `listing_entries = [{"id": "m", "context_length": 262144}]` and `engine_unreachable = True`: context 262144, the note contains `context length read from /v1/models where stated`, and `transcription_budget(result.models[0].context_length).response_reserve == MAX_TRANSCRIPTION_TOKENS` (the first scenario in `openspec/changes/archive/2026-12-17-add-server-reported-context/specs/model-bridge/spec.md` exactly);
   - with `listing_entries = [{"id": "m", "context_length": 4096}]` and `engine_unreachable = True`: context 4096 and `transcription_budget(result.models[0].context_length).response_reserve == 1024`;
   - parametrized invalid listing values (`"128K"`, `0`, `-1`, `True`, absent) with `engine_unreachable = True` and every entry carrying `id`: context `None` and the note contains `context length unknown`;
   - the existing `test_an_unreachable_engine_config_is_reported_as_unknown_context` is unchanged and passes.

5. In `tests/integration/test_ai_off_surfaces.py`, add `listing_entries: list[dict[str, Any]] | None = None` to `stub_strata` and serve it from `/v1/models` when set (else the current id list). Add one case with `engine_context=None` and `listing_entries=[{"id": LISTED_MODEL_ID, "meta": {"n_ctx": 65536}}]` asserting the printed preflight contains `listed-model — loaded, 65536 tokens, text only`.

6. Verify, recording each command's exit code and output in `.scratch/changes/add-server-reported-context/acceptance.md`. Prerequisites for the gate commands: `uv sync` (the `gpro` entry point), `web/node_modules` for `--frontend`, and Playwright Chromium for `--browser`; `openspec` must be on `PATH` for the validate command:

   - `uv run python scripts/gate.py --slice ai` exits 0, run once after step 2 and again after step 5;
   - for the live commands only, set `$env:GPRO_STRATA_BASE_URL = 'http://127.0.0.1:8080/v1'` (PowerShell) with the gateway serving a vision-capable model, and remove it (`Remove-Item Env:GPRO_STRATA_BASE_URL`) before the full gate so the hermetic suite keeps its default address: `uv run python scripts/m1_acceptance.py` exits 0 with its printed tally showing 0 failed and the live corridor item PASS (0 skipped, 0 blocked). The live item runs whenever preflight is available with a loaded model; when the gateway demonstrates no vision, the item can FAIL, so record its PASS or FAIL and the cause rather than a silent skip. An unreachable server or no loaded model makes it SKIP, which needs the same human sign-off as an unrun live check. A PASS here can still mean the guard refused the extraction whole, so the demo's queue check below is the discriminating proof;
   - `uv run scripts/live_acceptance_demo.py strata tests/fixtures/llm/strata-page.jpg` exits 0, which means a proposal was queued (the script returns 1 when the queue is empty). Read the evidence lines, not exit 0: the `review accept` output (`accepted`) for the proposal, the post-decision status (re-run `review queue` or query `.scratch/live_acceptance.db`), and `gpro chain` (the claim-chain command), whose `verdict:` line is expected to say `not proven` (a `proven` verdict is recorded and investigated, never silently accepted). The demo returns 0 even when the accept step fails. A non-zero result means the corridor did not complete: record the exact refusal (ceiling, citation guard, or other; the citation guard is the value and quote check in `extraction.validate_field`) and treat a remaining cause other than context as a separate change;
   - `uv run python scripts/gate.py --full --frontend --browser --acceptance` exits 0 (GREEN) without the live address exported; its m1 lane skips live items when the Strata preflight does not print `vision (transcription)` (server unreachable, no loaded model, or no vision model) — if a Strata app runs at the default address, the lane runs live and a RED is handled as below. If it is RED only on a live corridor item, record the RED with that single failure and keep it for the separate change rather than re-running until green;
   - `openspec validate add-server-reported-context --strict` exits 0.

   If the local gateway is not running, record the live checks as not run and keep the static results; a check without its exit code is never recorded as passed, and a live check left unrun requires explicit human sign-off before the change is reported done.

7. After the gate runs, mark each completed item in `openspec/changes/archive/2026-12-17-add-server-reported-context/tasks.md` and append the exact command, exit code and counts recorded in `acceptance.md`; `2.2` is complete once every command's outcome is recorded, including a refusal, and `2.3` (archive) stays open for human sign-off. Before archive, delete `.scratch/changes/add-server-reported-context/` and clean the m1 and live scratch databases and media.
