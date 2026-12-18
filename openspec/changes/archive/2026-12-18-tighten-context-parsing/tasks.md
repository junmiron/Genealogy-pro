# Tasks

## 1. One context-length rule

- [x] 1.1 Move `_positive_int` to `lmstudio.py`, use it in `_from_native`, and import it in `strata.py`.
  - 2026-12-18: `_from_native` selects `_positive_int(loaded_context_length) or _positive_int(max_context_length)`; `strata.py` imports the predicate from `.lmstudio`.
- [x] 1.2 Unit tests: a boolean loaded context falls back to the maximum, and a boolean-only entry reports no context.
  - 2026-12-18: `uv run pytest tests/unit/ai/test_lmstudio.py tests/unit/ai/test_strata.py -q` exit 0.

## 2. Verification

- [x] 2.1 Run the AI gate slice and validate the change.
  - 2026-12-18: `uv run python scripts/gate.py --slice ai` exit 0, GREEN; `openspec validate tighten-context-parsing --strict` exit 0, change is valid.
