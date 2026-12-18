# Proposal

## Why

The app resolves its model server through a registry of two named backends, `lmstudio` and `strata`. Both speak the same OpenAI-compatible wire, and so do the many other local servers a researcher may run (llama.cpp, vLLM, the basalt gateway used in this session). None of them can be selected by name today, so a user must pretend their server is one of the two, and the Strata probe spends a request on an `/api/engine` endpoint the server does not have.

## What Changes

- A third registered backend, `openai`, for any OpenAI-compatible server: address from `GPRO_OPENAI_BASE_URL` (default `http://127.0.0.1:8080`), a probe that reads `/v1/models` (context from `meta.n_ctx` or `context_length`), demonstrates vision with the 1x1 probe image and probes `/v1/embeddings`. It never asks for `/api/engine`.
- `--backend openai` works in every command that takes a backend, and document intake treats it as strict like the two named backends.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-bridge`: a generic OpenAI-compatible server is a registered backend with its own address setting.

## Impact

- New `src/genealogy_pro/ai/openai_compatible.py`; `src/genealogy_pro/ai/backends.py`; `src/genealogy_pro/app/document_intake.py` (strict set); `src/genealogy_pro/ai/README.md`
- `tests/unit/ai/test_backends.py`, new `tests/unit/ai/test_openai_compatible.py`
- No new dependency: the wire is the one `lmstudio.py` already speaks.
