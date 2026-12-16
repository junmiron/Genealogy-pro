# Tasks

## 1. Browser component and trial

- [x] 1.1 Add the optional `assisted` extra and detect its absence; verify the app and tests run without it.
- [x] 1.2 If CEMLA's derived method permits it, ask the user, then run one live headed search by hand through Playwright; report whether the page accepts it. If not permitted, record that the trial was skipped and why.
  - 2026-12-16: skipped. `derive_access` reads CEMLA as `manual` ("the terms have not been read"), so a live search is not permitted; the recipes are exercised on synthetic fixtures instead.

## 2. Session and handoff

- [x] 2.1 Build the session manager with host limits and timeout; verify against local fixture pages, including a redirect to another host and cleanup after each ending.
- [x] 2.2 Add captcha relay and headed-window fallback; verify with a fixture captcha that the answer reaches the same session and nothing is stored.

## 3. CEMLA recipe

- [x] 3.1 Write the recipe and synthetic fixtures for results, no results, challenge, blocked and changed layout; verify each is classified correctly.
- [x] 3.2 Connect it as an executor for research run items; verify rows reach the review queue as pending proposals only.
  - 2026-12-16: `tests/unit/app/test_assisted_runs.py` 11 passed, `tests/integration/test_assisted_search_api.py` 6 passed; `uv run python scripts/gate.py --full` GREEN (2845 passed, every branch tier OK).

## 4. Screen

- [x] 4.1 Add the A2UI adapter and captcha and candidate cards; verify with vitest tests.
- [x] 4.2 Offer the search button only on permitted sources; verify a manual source shows link and paste box only.
  - 2026-12-16: `deep-research-queue.interaction.test.tsx` 8 passed; web gate `tsc --noEmit`, 263 vitest tests passed, `vite build` OK.

## 5. Verification

- [x] 5.1 Run `uv run python scripts/gate.py --full`, the web tests, one end-to-end run on fixtures and `openspec validate add-assisted-search --strict`; report commands, exit codes and counts.
  - 2026-12-16: `gate.py --full` exit 0, GREEN, 2845 passed, every branch tier OK; `npm run test` (web) exit 0, 46 files, 263 passed; `pytest tests/e2e/test_assisted_search_browser.py` exit 0, 11 passed on local fixture pages; `openspec validate add-assisted-search --strict` exit 0, change is valid.
