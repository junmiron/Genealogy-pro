# Tasks

## 1. Listing-reported context

- [x] 1.1 Add `_context_from_listing_entry` (positive non-boolean int; `meta.n_ctx` then `context_length`) and set each `_models_from_listing` entry's `context_length` from it; update the module and function docstrings.
- [x] 1.2 Resolve context in `strata.preflight`: use `/api/engine`'s value when it states one, else each entry's listing context, and report the source in `Preflight.note` (`context length read from /v1/models where stated` or `context length unknown`).
- [x] 1.3 Unit tests in `tests/unit/ai/test_strata.py`: helper edge cases, engine fallback, engine precedence, per-entry context, invalid listing values, and the context-to-budget mapping.
  - 2026-12-17: `uv run pytest tests/unit/ai/test_strata.py -q` exit 0, 53 passed.
- [x] 1.4 Integration case in `tests/integration/test_ai_off_surfaces.py` where the listing states context and `/api/engine` returns 404.
  - 2026-12-17: `uv run pytest tests/integration/test_ai_off_surfaces.py -q` exit 0, 9 passed.

## 2. Verification

- [x] 2.1 Run the AI gate slice.
  - 2026-12-17: `uv run python scripts/gate.py --slice ai` exit 0, GREEN, 274 backend AI tests passed; ruff format/check, mypy, workspace hygiene and changelog gate OK.
- [x] 2.2 With the gateway at `http://127.0.0.1:8080/v1` serving the model, run `uv run python scripts/m1_acceptance.py`, `uv run scripts/live_acceptance_demo.py strata tests/fixtures/llm/strata-page.jpg` and `uv run python scripts/gate.py --full --frontend --browser --acceptance`; record each exit code and output in `.scratch/changes/add-server-reported-context/acceptance.md`.
  - 2026-12-17: preflight reports 262144 tokens from the listing; m1 acceptance exit 0, 41 of 41 verified, 0 skipped, 0 blocked, 0 failed; live demo exit 1, the citation guard refused the model's invented person (the ceiling is no longer the cause); final hermetic full gate exit 0, GREEN, 528.7s.
- [ ] 2.3 Run `openspec validate add-server-reported-context --strict`; archive the change only after human sign-off.
  - 2026-12-17: `openspec validate add-server-reported-context --strict` exit 0, change is valid; archive awaits sign-off.
