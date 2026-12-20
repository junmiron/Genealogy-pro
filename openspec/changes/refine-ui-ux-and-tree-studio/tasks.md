# Tasks

## 1. People directory and shared context

- [x] 1.1 Add live-person listing to `PersonRepository`, expose `GET /api/persons` with `q` and `limit`, and verify with integration tests that live people are returned, retired people excluded, and filtering/limit work.
- [x] 1.2 Add `fetchPeopleDirectory` to `web/src/lib/api.ts`, `readPeople` to `web/src/lib/workspace-reads.ts`, and verify with frontend tests.
- [x] 1.3 Load the directory in `main.tsx`, auto-select the first person on section routes when none is selected, pass the directory to the router/tree studio, and verify `main.interaction.test.tsx` passes.
- [x] 1.4 Propagate `personLabel` to timeline, world map, deep research and document ingest views and verify their tests.

## 2. Shell and visual system

- [x] 2.1 Refactor `workspace-header.tsx`: remove inline styles, add locale toggle and dismissible error, clean action controls, keep existing test/e2e class contracts, and verify `workspace-header.interaction.test.tsx`.
- [x] 2.2 Strip decorative emoji from `lib/i18n.ts`, add new catalog keys for tree/inspector/workflow strings, add document language sync, and verify `i18n.test.ts` and `i18n.interaction.test.tsx`.
- [x] 2.3 Add workspace/header/context-bar/tree/inspector/modal CSS tokens and responsive layout in `web/src/styles.css`; verify `npm run build`.

## 3. Tree studio and inspector

- [x] 3.1 Implement pure vertical generation layout and fit transform in `web/src/lib/tree-layout.ts` with unit tests covering generations, ordering, non-overlap and fit.
- [x] 3.2 Refactor `tree-canvas.tsx`: vertical edges, band classes, witness-count buttons opening chains, accessible card buttons, pan/zoom/fit controls and legend; verify with component tests.
- [x] 3.3 Refactor `tree-studio.tsx`: directory-backed focus selector, shared person sync, polished toolbar/empty state, shared `Dialog` forms; verify `tree-studio.interaction.test.tsx` and new interaction tests.
- [x] 3.4 Refactor `profile-drawer.tsx` into tabbed inspector with living status, research shortcuts and one relative-add flow, preserving unlink/delete confirmations; verify `profile-drawer*.test.tsx`.

## 4. Research workflow and documentation

- [x] 4.1 Add research workflow next-step guide to the coverage dashboard with section/person navigation while keeping `CoveragePanel` free of buttons and percentages; verify dashboard and coverage tests.
- [x] 4.2 Update `docs/ui.md` route/API documentation and `docs/ui.md` route table test; verify `docs-routes.test.ts`.
- [x] 4.3 Write review/competitor notes in `.scratch/changes/refine-ui-ux-and-tree-studio/ui-ux-review.md` and verify workspace hygiene.

## 5. Verification

- [x] 5.1 Run `npm run lint`, `npm run test`, `npm run build` in `web/` and record exit codes and counts.
- [x] 5.2 Run targeted backend tests for people directory/person/tree and `uv run python scripts/check_workspace.py`.
- [x] 5.3 Run the full relevant gate (`uv run python scripts/gate.py --full --frontend`) or document any unavailable check; inspect a live screenshot of the tree view if a server can be started.

## 6. Legacy localization and browser paths

- [x] 6.1 Localize chain, conflicts, coverage, proposal, tree/timeline panels and their format helpers with locale-aware catalog keys; verify English helper tests and Spanish localization tests pass.
- [x] 6.2 Localize deep research, GEDCOM import, AI status, document ingest, consistency, custom sources, error boundary, person page, identity/review queues, world map and life timeline; verify no hardcoded Spanish/English chrome remains in touched legacy components.
- [x] 6.3 Isolate the Playwright browser-path settings home and skip the first-run wizard in the e2e fixture; verify `uv run pytest tests/e2e -q` passes.
- [x] 6.4 Re-run `npm run lint`, `npm run test -- --run`, `npm run build`, the browser-path suite and the full gate after the final edit.

