# Design

## Context

`strata.preflight` calls `_context_from_engine(/api/engine)` once and applies the result to every listed model, falling back to each listing entry's own context only when the engine states none. The engine answer has two parts: `expert`, a list of settings whose `ctx.length` entry carries `applies: "Next model load"`, and `engine`, which reports `running`. In the recorded Strata answer `engine.running` is `false` and the engine `status` is `stopped`, while the gateway lists a model that answered a vision probe and a chat. One recording does not tell us what `running` means for a gateway that routes to a model it did not start.

## Goals / Non-Goals

**Goals:** preflight never reports a larger context than any number the server stated for the loaded model, unless a running engine says so; the budget formulas stay as they are.

**Non-Goals:** reading anything else from `/api/engine`; changing the string handling of `ctx.length` (`128K`); changing the LM Studio path; probing the real window by sending a long prompt.

## Decisions

- **Confirmed means `engine.running is True`.** A missing field, `false`, a string or any other value is not confirmed. A boolean-only test matches the rule from `tighten-context-parsing`: a statement is a typed value, not a truthy one.
- **`applies` is not used.** `applies: "Next model load"` is a static label on every entry, so it cannot show whether this value was loaded. It is mentioned in the spec only as the reason the value can be pending.
- **Precedence when unconfirmed:** the listing's `meta.n_ctx` is the loaded runtime window and is used alone. If it is absent, the smaller of the engine value and the listing's `context_length` is used, because `context_length` often describes the model maximum and the pending engine value may be above the loaded window; the smaller never overstates either. If only the engine value exists it is used with a note.
- **One engine read, per-model choice.** The engine value is still read once. The choice is made per listed model, since listing entries can differ.
- **Notes.** Whenever the engine value was not trusted outright, the note names which source each context came from, so `gpro ai preflight` shows it.

Alternatives considered:

1. Keep engine precedence. Rejected: it can overstate the window and truncate silently.
2. Always the smaller value. Simpler, but it throws away a running engine's number even when a listing only states a model maximum, and it still trusts a pending value when the listing is silent.
3. Trust the engine only when running, else use the listing. This is the chosen shape, with the smaller-value rule where the listing is not a runtime window.

## Risks / Trade-offs

- **A pending value that is the only number stated is still used.** The budget can then be too large. The alternative, reporting unknown, falls to the 8192 default and can make a working server refuse pages. The note makes the risk visible, and flipping this one case to unknown is a single branch.
- **`running` may not mean what we assume.** The recording shows `false` beside a serving model, so a real gateway may never report `true`. Then every engine value is treated as pending and the listing or the smaller-value rule decides. This is safe but may use less of a large real window. Task 3.1 checks it against a live Strata.
- **A running engine may still have a changed, unloaded setting.** Nothing in the payload tells us; this change does not claim to close it.

## Migration Plan

No schema or data change. Behaviour changes only for gateways whose engine answer is not running, or has no running flag, and states a context different from the listing.

## Open Questions

- What `engine.running` reports on a live Strata with a loaded model. Task 3.1 answers it; if it is `false` there too, the rule needs a second signal.
  - 2026-12-18: deprecated, not answered. The generic OpenAI-compatible backend (`add-openai-compatible-backend`) reads context from the listing and does not use `/api/engine`; this question stays relevant only for the `strata` backend against a real Strata app.
