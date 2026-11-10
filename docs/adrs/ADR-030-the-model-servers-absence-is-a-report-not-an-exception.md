# ADR-030 — The model server's absence is a report the screen can show, not an exception

Status: accepted (Task 1.22, SPEC §6 §1 "cached; surfaced in Settings", §14 acceptance 7). Ratified 2026-11-10.

Code: `src/genealogy_pro/app/routes/ai.py`, `src/genealogy_pro/app/schemas.py`,
`web/src/lib/ai-status.ts`, `web/src/components/ai-status.tsx`,
`tests/integration/test_ai_status_api.py`, `web/src/lib/ai-status.test.tsx`.

## Context

SPEC §14 acceptance 7 says that with the model server off, items 1, 3, 4, 5 and 6 still work, "with
AI affordances visibly disabled rather than erroring". The CLI satisfies this: `gpro ai preflight`
prints a reason and a fix and exits 0. The browser has no equivalent surface — the dashboard shows
coverage, and the review queue shows whatever the queue holds. A researcher looking at the screen
cannot tell whether the AI is off, on, or broken, and "silently missing" is not the same thing as
"visibly disabled".

Two problems come with adding the surface:

1. **A status endpoint that probes on every request is slow.** A Strata probe is a round trip to
   `/v1/models`, another to `/api/engine`, and a vision probe per loaded model. A dashboard that
   re-probed on every paint would be slower than the read-only queries it is reporting on. SPEC §6
   §1 says the preflight is "cached"; without a cache, the endpoint is a performance bug dressed as
   a feature.
2. **The panel could claim more than the probe measured.** A model id that contains "vl" is not
   evidence of vision. The report must carry only what the probe demonstrated, and the affordances
   that are off must be named rather than omitted, or the screen looks complete when it is not.

## Decision

**`GET /api/ai/status` returns the preflight as data, and never raises.** An unreachable server is a
200 with `available: false`, a `reason`, and `off` naming every AI affordance. The only failure the
route can produce is a 422 for a backend name that is not in the registry, which is a client error,
not a model-server state.

**One probe per cache window, keyed on backend and address.** The cache lives in the router closure,
so an app built against a stub in a test cannot leak its probe into an app built against a real
server. `?refresh=true` re-probes on request — a researcher who has just started the server can name
the fact they want shown. The test proves the cache by counting requests at the stub, not by
comparing two responses that happen to look alike.

**The affordance list is derived from demonstrated capabilities, in the order the app uses them.**
`page transcription` needs a demonstrated vision model; `field extraction`, `place resolution` and
`proof argument drafting` need a chat model; `embedding search` needs a demonstrated embeddings
route. Nothing is inferred from a model name or a vendor field.

**The panel has no controls.** Transcription and drafting are CLI commands in M1. Rendering a
disabled button for a feature the app does not yet have is a control the researcher cannot use,
which is a worse signal than a sentence that says what is off and why.

## Alternatives considered

- **Probe on every request.** Rejected: a dashboard that re-runs a three-endpoint probe per paint
  makes a read-only screen slower than the database behind it, and SPEC §6 §1 already says the
  preflight is cached.
- **Report capability from a vendor field.** Rejected: Strata's `readImages` toggle described a UI
  beginner mode, not the loaded instance, and a model id containing "vl" is a name, not a
  demonstration. The registry's own rule (ADR-026) is that a capability is proved by the probe.
- **Render a disabled "Transcribe" button.** Rejected: a control that cannot be used is not the same
  as an affordance that is visibly off, and the app has no transcription endpoint to point it at yet.
- **Global module-level cache.** Rejected: every test builds its own app over its own database and its
  own stub gateway. A shared cache would let one test's probe answer another test's question.

## Consequences

- The browser and the terminal can no longer disagree about whether the model is there: both render
  the same `Preflight`, and `to_status` is the only place it becomes JSON.
- A stale status is possible for up to the cache window. The honest bound is that the panel says
  which address it asked and offers `refresh`; the panel is not a monitoring system.
- Adding a backend means adding a registry row and a probe; the route, the schema and the panel do
  not change.
