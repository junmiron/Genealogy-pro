# ADR-026 — A second model backend sits behind one registry, and capability is proved, not parsed

Status: accepted (Task 1.19, SPEC §6 §1, §12). Ratified by the user's request on 2026-11-10.

Code: `src/genealogy_pro/ai/backends.py` (`BACKENDS`, `resolve_backend`, `preflight_for`),
`src/genealogy_pro/ai/strata.py`, `src/genealogy_pro/ai/lmstudio.py` (`ChatClient`, `HttpTransport`),
`tests/unit/ai/test_backends.py`, `tests/unit/ai/test_strata.py`.

## Context

SPEC §6 §1 named LM Studio as v1's only provider and made adding another a question to ask rather
than a decision to make. The user asked for Strata. The tempting implementation is a flag: `if
backend == "strata"` here, `elif` there. That works until a third server arrives, and it breaks the
rule SPEC §6 §1 states — *the client interface stays provider-neutral* — because the corridor
(transcription, extraction, the guard) would start knowing which vendor answered.

The second trap is knowledge. LM Studio publishes a native catalog that says whether a loaded model
carries a vision projector (`mmproj`). Strata's `/v1/models` is a routing list: it names the loaded
instances and says nothing about context or vision. Its `/api/engine` reports a context length and a
`readImages` toggle that described a UI beginner mode, not the loaded model. Trusting that field
would let the app claim a capability the server never demonstrated — exactly what SPEC §6 §1
forbids.

## Decision

**One registry, one report shape.** `BACKENDS` maps a name to a `Backend` (address, environment
variable, probe). Every command resolves a backend once and calls `preflight_for`, which returns the
same `Preflight` the LM Studio bridge has always returned. Nothing outside `ai/` names a provider.
LM Studio stays the default; `--backend strata` or `GPRO_AI_BACKEND=strata` selects the other.

**The transport is shared, the discovery is not.** `ChatClient`, `HttpTransport`, `TokenBudget`,
`FixtureTransport` and `RecordingTransport` live in `lmstudio.py` and are used unchanged by Strata —
both speak the OpenAI-compatible wire. Capability discovery is per-backend: LM Studio reads its
native catalog; Strata reads `/v1/models` plus `/api/engine` for context.

**Vision is answered by showing the model a picture.** Strata has no field that says "this instance
can see", so the probe builds a 1×1 red PNG from `struct` and `zlib` and asks for the colour. `vision`
is true only when the reply names red. An empty reply is retried once before the model is called
blind — an empty answer is not the same evidence as a refusal.

**A capability the endpoint does not answer is reported as absent.** Strata returns 404 for
`/v1/embeddings`; the probe records `embeddings: False`, and the vector index cannot be built from
it. That is a narrower app, not a broken one.

## Alternatives considered

- **A boolean flag inside the transcription and extraction code.** Rejected: the corridor would know
  the vendor, and every future backend would touch files that are already tested against the rules.
- **Trust `/api/engine`'s image flag.** Rejected: measured on a running Strata instance, it reads
  `readImages: False` while the loaded model answered a colour probe correctly. A field describing
  the app's beginner mode is not a statement about the model.
- **Ask the model a question with no image and infer vision from its fluency.** Rejected: a text model
  can guess that a red pixel is red. Only the request that carries the image distinguishes seeing from
  guessing.
- **A dependency-injection provider interface (a `Provider` base class, a plugin entry point).**
  Rejected for v1: two adapters that return the same dataclass do not need an abstract layer, and a
  plugin mechanism invites installing a remote provider SPEC §6 §1 does not allow.
- **Make LM Studio the only backend and treat Strata as an LM Studio base URL.** Rejected: it would
  read the native catalog of a server that has none, and report `context_length: None` and `vision:
  False` as facts about a model that can in fact see.

## Consequences

- Adding a third local server is one row in `BACKENDS` plus one probe function; the corridor is
  untouched, which is testable and tested (`test_backends.py` proves dispatch returns the same
  report shape for both).
- Capability claims are now slower to make: a Strata preflight sends a real image per loaded model.
  On a machine with several models loaded, that is one chat request each, inside the preflight
  timeout.
- Vector search is unavailable on Strata until it exposes embeddings. The app says so in
  `gpro ai preflight` rather than failing later, consistent with SPEC §12's no-silent-degradation
  rule.
- The probe PNG is generated in source rather than embedded as a base64 literal, so a reader can
  verify it is a 1×1 red pixel instead of taking a blob on trust.
