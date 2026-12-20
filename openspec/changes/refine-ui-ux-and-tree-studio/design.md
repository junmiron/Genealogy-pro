# Design

## Context

The React workspace is a reader over FastAPI routes: it renders server-computed bands, witness counts and verdicts and never computes adjudication. The existing shell has a 860px max-width, a large two-level header, a standalone person search that is only populated after a person route is opened, a coverage-driven people list in the tree studio, a generation-column tree layout that does not use viewport space well, and mixed Spanish/English inline-styled components. Competitor review (MyHeritage, FamilySearch, Ancestry, RootsMagic, WikiTree, Gramps) shows a consistent pattern: a person-centered hub with stable header, tabs for details/family/sources/timeline, a tree canvas with fit/find controls, a side inspector, and explicit next research actions.

## Goals / Non-Goals

**Goals:**
- Make person context shared and persistent across the shell and all research views.
- Replace coverage-derived people lookup with a real live-person directory endpoint.
- Make the tree canvas readable, fitted, keyboard accessible and visually calm.
- Give the person inspector structured tabs, clear research next steps and one authoring flow.
- Establish a consistent visual system and bilingual strings across shell/tree/drawer.
- Keep all existing evidence/adjudication rules and API contracts intact.

**Non-Goals:**
- No new adjudication, scoring or client-side filtering of evidence.
- No new dependencies, no backend schema changes, no migration.
- No full rewrite of every legacy panel; shared CSS tokens and layout improvements apply across them.
- No change to existing destructive confirmation semantics or tree authoring provenance.

## Decisions

1. **Directory endpoint instead of UI filtering of coverage.** Add `PersonRepository.list_live()` and `GET /api/persons?q=&limit=`, returning `id`, `label` and optional birth/death years. The route is read-only and deterministic. The shell fetches it through the workspace cache (`readPeople`) and passes it to the tree studio; recent persons remain local store state. Alternative: paging `/api/coverage` or showing only tree nodes. Rejected: coverage is a reporting read and the existing spec forbids using it as the directory; tree nodes miss people outside the depth window.

2. **Vertical generation layout with barycentric ordering.** Extract pure layout math into `lib/tree-layout.ts`. Groups nodes by generation (higher generation = older = top), initializes order from server BFS order, then runs deterministic barycenter sweeps over parent-child adjacency with min-gap collision resolution and row centering. `fitTransform(bounds, viewport)` computes zoom/pan to make all nodes visible. The tree remains a rendering of server links; layout never changes which links exist. Alternative: keep the simple grid columns. Rejected: it produces overlapping/clipped cards and ignores family proximity.

3. **Tree canvas as controlled viewport.** Use pointer events for pan, wheel for zoom (clamped), buttons for zoom/fit, and `ResizeObserver` fallback to window resize. Witness counts are HTML buttons positioned at link midpoints so they are keyboard reachable and open the chain (no client-side scoring). Cards are buttons with `aria-pressed`; line classes carry the server band and dashed flag.

4. **One person authoring flow.** The profile drawer owns adding relatives; card hover action strips and TreeCanvas's duplicate modal are removed. TreeStudio keeps one relative modal (using the shared `Dialog` primitive) and the create-first-person modal. This reduces duplicate forms and gives auto-filled surname, birth/death/living and existing-person linking one path.

5. **Structured inspector.** Replace inline-styled drawer with CSS classes and three tabs: Overview (vitals, living status from `/api/person/{id}`, counts, research shortcuts), Family (relationship list, add-relative grid), Edit (existing update form). Destructive confirmations remain `ConfirmDialog` with the same Spanish/English text so existing safety tests hold.

6. **Shared context propagation.** `TreeStudio` receives the shell directory and optional callbacks, syncs selection via `workspaceStore.dispatch({ type: "selectPerson" })`, and calls `onSelectPerson` when focusing a root. Shell auto-selects the first directory person on section routes when none is selected. Destination router passes `personLabel` to timeline, map, deep research and ingest so they display a name instead of an ID.

7. **Visual system via CSS tokens and overrides.** Extend `:root` with surface/border/shadow/radius/font variables, switch body UI font to a system sans stack, widen the shell, compact the header, unify tabs/buttons/inputs, and append scoped workspace/tree/drawer styles. Decorative emoji are removed from the i18n catalog and touched components; textual labels remain. Existing component class names used by e2e tests are preserved.

8. **Legacy panels through the same catalog.** Every component outside the shell/tree/inspector reads `useLocale()` and takes its chrome from `lib/i18n.ts`; format helpers in `chain-format`, `conflict-format`, `coverage-format`, `queue-format`, `living-wording`, `ai-status` and `tree-format` accept an optional locale whose default remains `en`, so direct unit tests keep their English contract while rendered panels follow the selected language. Server-provided prose (headlines, findings, lead descriptions, reasons) stays verbatim because the browser does not re-author evidence.

9. **Isolated browser-path settings.** The Playwright fixture builds a temporary `SettingsStore` with `setup_choice=skip` and injects it through `create_app(setup_router=...)`, so the e2e suite exercises the workspace without mutating the developer's real `%LOCALAPPDATA%` settings and without the first-run wizard masking the shell.

## Risks / Trade-offs

- [Existing frontend tests assert old labels/behaviors] → Update tests intentionally where the spec changed (directory resource, copy) and add layout/context tests; keep behavior assertions stronger than before.
- [Barycenter layout can look sparse with few nodes] → Center rows around their averaged desired positions and fit to viewport; use consistent card width/gap so a 10-node tree reads clearly.
- [ResizeObserver absent in jsdom] → Guard feature detection and use a deterministic fallback viewport size; pure fit function has unit tests.
- [i18n catalog emoji removal could break exact-string tests] → Only one test asserts an emoji title; update it to the cleaned label. All other tests assert text substrings or placeholders that remain.
- [Auto-selecting a person changes initial view context] → Only applies on section routes with no selected person; person routes remain authoritative; selection stored only in memory/recent list, no URL rewrite.

## Migration Plan

No data migration. Ship frontend and backend together: deploy backend first (new read route is additive), then frontend build. Rollback is a code revert; no persisted format changes. `web/dist` is rebuilt by the normal frontend gate.

## Open Questions

None.
