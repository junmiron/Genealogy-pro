# Design

## Context

`backends.Backend` is `(name, env var, default URL, probe)`, and `resolve_backend` is the only place that branches on a backend name; its docstring calls adding a row the documented way to add a server. `strata.preflight` already tolerates a missing `/api/engine`, but it asks that endpoint and writes Strata-specific notes, and its setting belongs to Strata.

## Goals / Non-Goals

**Goals:** any OpenAI-compatible local server selectable by name, with its own address setting, and no vendor-specific request.

**Non-Goals:** the hosted OpenAI API or any credential; changing the two existing backends; changing the default backend.

## Decisions

- **A new module `openai_compatible.py`** with `DEFAULT_BASE_URL = "http://127.0.0.1:8080"` and `ENV_BASE_URL = "GPRO_OPENAI_BASE_URL"`, and a `base_url_from_env` that strips a trailing `/v1` like the others.
- **Reuse the shared probes from `strata.py`** (`_models_from_listing`, `_probe_model`) inside the same package instead of copying them; a second listing parser would drift from the one the tests already cover.
- **No `/api/engine` request at all**: the generic probe reads context only from the listing, so its note never mentions a Strata endpoint.
- **Registered as `openai`**, and added to `document_intake._STRICT_BACKENDS`, because choosing a backend explicitly should fail loudly rather than fall back to OCR.

## Risks / Trade-offs

- **The name `openai` may suggest the hosted API.** The guidance text and the README say local-only; no credentials are read.
- **A server that states no context gets the 8192 default.** That is the same rule as the other backends and is reported in the note.

## Migration Plan

No schema or data change. Existing backends and the default are unchanged; the new name is additive.

## Detailed Implementation Plan

**Target files:** `src/genealogy_pro/ai/openai_compatible.py` (new), `src/genealogy_pro/ai/backends.py`, `src/genealogy_pro/app/document_intake.py`, `src/genealogy_pro/ai/README.md`, `tests/unit/ai/test_backends.py`, `tests/unit/ai/test_openai_compatible.py` (new), `tests/integration/test_ai_recorded_fixtures.py` (the registry name set).

1. Create `openai_compatible.py`: `DEFAULT_BASE_URL`, `ENV_BASE_URL`, `base_url_from_env`, a `_GUIDANCE` naming the local server and its setting, and `preflight(base_url=None, *, transport=None, timeout=60.0)` that reads `/v1/models` through `strata._models_from_listing`, returns the same unavailable/shape/no-model states as `strata.preflight`, and for each entry calls `strata._probe_model` and reports `context_length` from the entry with the probe's vision and embeddings results.
2. Register the row in `backends.BACKENDS` and add `"openai"` to `document_intake._STRICT_BACKENDS`.
3. Add the module to `ai/README.md`'s interface list.
4. Tests: update `test_backends.py`'s expected name list and address assertion; add `test_openai_compatible.py` with a stub server that serves a listing carrying `meta.n_ctx`, a vision answer and an embeddings answer, records requested paths, and asserts the reported context and capabilities plus that `/api/engine` was never requested.
5. Verify: `uv run pytest tests/unit/ai/test_backends.py tests/unit/ai/test_openai_compatible.py` exits 0; `uv run python scripts/gate.py --slice ai` exits 0; `openspec validate add-openai-compatible-backend --strict` exits 0.
