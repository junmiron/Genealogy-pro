# Tasks

## 1. The generic backend

- [x] 1.1 Create `ai/openai_compatible.py` with its address setting and a probe that reads the listing (context included), demonstrates vision and probes embeddings, with no `/api/engine` request.
  - 2026-12-18: `openai_compatible.preflight` reuses `strata._models_from_listing` and `strata._probe_model`; `GPRO_OPENAI_BASE_URL`, default `http://127.0.0.1:8080`.
- [x] 1.2 Register it in `backends.BACKENDS`, add it to the document-intake strict set, and list it in `ai/README.md`.
  - 2026-12-18: `openai` row added; `_STRICT_BACKENDS` includes it.
- [x] 1.3 Tests: registry name/address list, and a stub-server probe case that asserts the context, the capabilities and that `/api/engine` was never requested.
  - 2026-12-18: `tests/unit/ai/test_backends.py` and new `tests/unit/ai/test_openai_compatible.py` exit 0; `test_ai_recorded_fixtures.py`'s registry set updated.

## 2. Verification

- [x] 2.1 Run `uv run pytest tests/unit/ai/test_backends.py tests/unit/ai/test_openai_compatible.py`, `uv run python scripts/gate.py --slice ai` and `openspec validate add-openai-compatible-backend --strict`; report commands, exit codes and counts.
  - 2026-12-18: targeted run exit 0 (14 passed); `gate.py --slice ai` exit 0, GREEN; `openspec validate --strict` exit 0, change is valid; `uv run python scripts/gate.py --full` exit 0, GREEN, 355.0s: 2900 passed, every branch tier OK (overall 3608/3958 branches, 91.16%), changelog gate 0 unsupported claims (`.scratch/reports/test/gate_full_openai_backend.txt`, record `20261218T172625Z.json`).
- [x] 2.2 Point `--backend openai` at the local gateway (`http://127.0.0.1:8080/v1`) and run `gpro ai preflight --backend openai`.
  - 2026-12-18: `gpro ai preflight --backend openai` exit 0: `Qwen4-35B-A3B — loaded, 262144 tokens, vision`, chat and vision model named, embeddings none, no note.

## Workflow follow-up

- Archive with the OpenSpec archive command after the gate passes.
