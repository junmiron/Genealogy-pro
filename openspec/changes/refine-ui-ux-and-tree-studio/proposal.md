# Proposal

## Why

The workspace has strong evidence-first behavior but its presentation is fragmented and hard to use: a narrow 860px shell cramps the tree canvas, tree selection is not shared with the rest of the workspace, the people directory is loaded from the coverage gap list, the interface mixes English and Spanish and decorative emoji, and the tree view lays generations out in arbitrary insertion order. A researcher cannot reliably move from "who is this person?" to timeline, sources, documents and review without losing context.

## What Changes

- Add a read-only people directory endpoint (`GET /api/persons`) backed by live person rows; the shell and tree studio use it instead of coverage gaps for person search and focus selection.
- Make person selection a true shared workspace context: select from the tree, focus selector or search updates every view, and section views receive the selected person's label instead of a raw id.
- Refresh the workspace shell and visual tokens: full-width responsive layout, compact professional header, unified navigation, context bar, cleaner buttons, forms, cards and focus states; remove decorative emoji from shell navigation and tree controls.
- Rework the tree studio: vertical generation layout with deterministic barycentric ordering, auto-fit to viewport, cleaner person cards, band/witness legend, keyboard/pointer pan and zoom, single add-relative flow in the details drawer, and clearer empty/loading/error states.
- Replace the profile drawer with a structured person inspector with Overview, Family and Edit tabs, living/status summary, research-tool shortcuts (timeline, map, deep research, document ingest, full profile, printable report) and the existing unlink/delete confirmations.
- Add a research workflow guide on the coverage dashboard with next-step shortcuts, while keeping the coverage panel itself decision-free and percentage-free.
- Finish localization of every legacy panel outside the shell/tree/inspector: chain, conflicts, coverage, review proposal card, tree/timeline panels, living wording, AI status, deep research, GEDCOM import, document ingest, consistency, custom sources, person page and queue views, plus their format helpers; locale-aware helpers keep their English defaults for direct callers.
- Make the Playwright browser-path fixture use an isolated temporary settings home with the first-run setup skipped, so the `--browser` e2e suite tests the workspace rather than the setup wizard.
- Update the app-shell UI specification, `docs/ui.md` route/API documentation, and frontend/backend tests.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `app-shell-ui`: person directory resource, shared person context across views, accessible and responsive tree studio, research workflow shortcuts, bilingual string coverage.

## Impact

- Backend: `src/genealogy_pro/storage/repositories.py` (live person listing), `src/genealogy_pro/app/routes/tree.py` (new `/api/persons` read), integration tests.
- Frontend: `web/src/main.tsx`, `web/src/components/workspace-header.tsx`, `tree-studio.tsx`, `tree-canvas.tsx`, `profile-drawer.tsx`, `person-combobox.tsx`, new `lib/tree-layout.ts` and `travel-layout` tests; `lib/api.ts`, `lib/i18n.ts`, `lib/workspace-reads.ts`, `views/dashboard.tsx`, `components/coverage-panel.tsx` compatibility; `web/src/styles.css`.
- Docs: `docs/ui.md`, OpenSpec delta spec.
- No new dependencies, schema migrations or changes to adjudication rules.
