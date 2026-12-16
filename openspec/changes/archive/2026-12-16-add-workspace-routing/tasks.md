# Tasks

## Target files

- Create: `web/src/lib/workspace-store.ts`, `web/src/lib/workspace-store.test.ts`, `web/src/lib/use-workspace.ts`, `web/src/lib/routes.ts`, `web/src/lib/routes.test.ts`, `web/src/lib/i18n.ts`, `web/src/lib/i18n.test.ts`, `web/src/test-setup.ts`, `web/src/components/dialog.tsx`, `web/src/components/dialog.test.tsx`, `web/src/components/person-combobox.tsx`, `web/src/components/person-combobox.test.tsx`, `web/src/views/destination-router.tsx`.
- Modify: `web/src/main.tsx`, `web/src/components/workspace-header.tsx`, `web/src/styles.css`, `web/src/lib/api.ts`, `web/package.json`, `web/package-lock.json`, `web/vite.config.ts`, `docs/ui.md`, `tests/e2e/test_browser_paths.py`, and the views and panels migrated in group 3 (`views/tree-studio.tsx`, `views/person-page.tsx`, `views/review-queue.tsx`, `views/identity-queue.tsx`, `views/archive-discovery.tsx`, `views/dashboard.tsx`, `components/deep-research-panel.tsx`, `components/document-ingest-panel.tsx`, `components/world-map-studio.tsx`, `components/life-story-timeline.tsx`, `components/custom-sources-panel.tsx`, `components/consistency-panel.tsx`, `components/ai-status.tsx`, `components/profile-drawer.tsx`, `components/gedcom-studio-modal.tsx`).
- No backend route change. `deep-research-panel.tsx` is touched only after `add-research-runs` task 3.2 merges.

## 1. Workspace store and mechanical fixes

- [x] 1.1 Create `web/src/lib/workspace-store.ts` with the state shape, `workspaceReducer`, actions (`navigate`, `selectPerson`, `clearPerson`, `setAiStatus`, `invalidate`, `fetchResource`) and LRU cache; unit tests cover navigation, person selection, invalidation by prefix, in-flight dedupe and eviction. Verify: `npm --prefix web test -- workspace-store`.
- [x] 1.2 Bind the store to React in `web/src/lib/use-workspace.ts` with `useSyncExternalStore`, and make `App` read its route from it. Verify: existing SSR tests still pass with `npm --prefix web test`.
- [x] 1.3 Replace the three non-boundary reloads (`web/src/main.tsx:75`, `web/src/views/tree-studio.tsx:559`, `web/src/components/gedcom-studio-modal.tsx:286`) with cache invalidation plus refetch; `error-boundary.tsx:41` is unchanged. Verify: a store test that invalidation refetches the affected keys, and the app keeps its route after a tree switch.
- [x] 1.4 Delete the DOM-injection navigation in `web/src/main.tsx:48-65`: `onOpenChain` resolves the claim through `GET /api/claims/{id}/chain` and opens the subject person through normal state; the person page reads its id from props, not from a submitted form. Verify: an interaction-free test for the resolver and a manual check that opening a claim reaches the subject person. The `#/claim/:id` route replaces this in group 3.
- [x] 1.5 Surface every frontend empty `catch` as an error state through a shared `ErrorBanner` (`web/src/main.tsx:33,37`; `workspace-header.tsx:49-51`; `deep-research-panel.tsx:82-84,112-114,161-163`; `profile-drawer.tsx:94`; `tree-studio.tsx:73-75`). The Python catches (`research/agent.py:118,246`) belong to Track C. Verify: one test per panel asserting the message renders when the request rejects.
- [x] 1.6 Define `--border: var(--rule)` in `:root` and scope the four duplicated selectors under their parent (`.timeline-card .card-top-bar`, `.timeline-card .modal-header`, `.timeline-card .modal-actions`, `.timeline-card .drawer-header`). Verify: `npm --prefix web run build` and a visual check of the tree card, timeline card and both modals.
- [x] 1.7 Dedupe the coverage and AI-status reads through the store (one key each) and remove the forced AI probe from the deep research panel's mount effect. Verify: a test that mounting the panel makes no `fetchAiStatus` call with refresh, and that coverage is fetched once per key.

## 2. Interaction test harness

- [x] 2.1 Add `jsdom`, `@testing-library/react`, `@testing-library/user-event` and `@testing-library/jest-dom` as dev dependencies, add `web/src/test-setup.ts`, and configure `web/vite.config.ts` with `environmentMatchGlobs` for `src/**/*.interaction.test.tsx`. Verify: `npm --prefix web test` passes and one sample `*.interaction.test.tsx` renders and clicks in jsdom while the SSR tests stay on node.

## 3. IA, routes, lazy mount and locale

- [x] 3.1 Create `web/src/lib/routes.ts` with the route table, matcher and parse/format functions for `#/<destination>/<section>`, `#/person/:id` and `#/claim/:id`; tests cover the default, an unknown hash, person and claim ids, and push versus replace. Verify: `npm --prefix web test -- routes`.
- [x] 3.2 Rewrite the shell: `DestinationRouter` with one lazy destination at a time (Suspense fallback), one error boundary per destination, header grouped by the five destinations, and only the active section mounted. Verify: an interaction test that navigating unmounts the previous section, and an e2e pass per destination.
- [x] 3.3 Add the person context: `PersonCombobox` over the tree-derived directory plus recent persons, one AI-status provider, and migrate the person pickers in the deep research, ingest, world map, timeline and person-page views to props; delete their local `<select>`s. Verify: a shell test asserting exactly one person control, and a test that no view probes AI on mount.
- [x] 3.4 Add `web/src/lib/i18n.ts` (catalog, `LocaleProvider`, `useLocale`, glossary) and migrate the shell plus the five destinations; locale comes from `gp.locale` or the browser language, with an override in Estado. Verify: a locale-switch test and a catalog-completeness test (every key has `es` and `en`).
- [x] 3.5 Adapt `tests/e2e/test_browser_paths.py` to navigate by route and stable roles instead of class selectors and the person-id input. Verify: `uv run playwright install chromium` once, then `uv run python scripts/gate.py --full --browser`.
- [x] 3.6 Update `docs/ui.md` with the route table, the person context and the frontend ownership rules; verify every documented route exists in `routes.ts` (a test reads the table).

## 4. Dialogs and accessibility

- [x] 4.1 Create `web/src/components/dialog.tsx` (native `<dialog>`, `showModal`, title/body/actions, focus restore) and `ConfirmDialog`; tests cover focus entering, Escape closing and focus returning. Verify: `npm --prefix web test -- dialog`.
- [x] 4.2 Replace `window.confirm`/`alert` in `profile-drawer.tsx:137,145,154,161` and `custom-sources-panel.tsx:79` with `ConfirmDialog`. Verify: tests for the delete and unlink paths.
- [x] 4.3 Migrate the ad-hoc modals in `workspace-header.tsx` and `gedcom-studio-modal.tsx` to `Dialog`. Verify: a keyboard e2e path opens, traps, closes with Escape and restores focus.

## 5. Integration checks

- [x] 5.1 Run the full gates: `npm --prefix web test`; `npm --prefix web run build`; `uv run python scripts/gate.py --full --frontend`; `uv run python scripts/gate.py --full --browser`. Verify: exit 0 with pass counts recorded in the change.
- [x] 5.2 Check every success measure: grep for `window.location.reload` (only the error boundary), `document.querySelector` navigation (none), empty `catch` (none in `web/src`); reload a deep link per destination; confirm one person control; confirm the p95 budget tests still pass (`tests/integration/test_perf_budgets.py`, `test_tree_read.py`).

## Verification evidence (2026-12-16)

- `npm --prefix web test`: 44 files, 251 tests passed.
- `npm --prefix web run build`: tsc clean, vite build OK.
- `uv run python scripts/gate.py --full --frontend --browser`: GREEN - 2792 backend tests passed, 8 Playwright paths passed, frontend lint/tests/build OK, ruff/mypy/workspace hygiene OK. Record: `.scratch/gate-records/20261216T090006Z.json`.
- Success measures: `window.location.reload` only in `components/error-boundary.tsx`; no `document.querySelector` in `web/src`; no empty `catch` in `web/src`.
- Deep links: `test_every_destination_restores_from_its_deep_link` reloads all 12 section routes in Chromium.
- i18n: the shell and the five destinations' route screens read from `lib/i18n.ts`; the locale override lives in Estado. `deep-research-panel.tsx` waits for `add-research-runs` task 3.2, and the remaining child panels migrate per screen as the design states.

## Workflow follow-up

- Run `egm-review` on this change's design and tasks before implementation.
- Archive after Tier 2 gates pass and the review requirements are satisfied.
