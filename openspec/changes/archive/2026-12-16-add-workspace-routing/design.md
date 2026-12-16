# Design

## Context

See `proposal.md` - Why. Current state that shapes this design:

- `web/src/main.tsx` renders 13 always-mounted sections; `workspace-header.tsx` defines 11 tabs and scrolls to them. There is no router and no URL state.
- Coverage is fetched three times on cold load and AI status three times (including a forced probe from the deep research panel).
- `web/src/main.tsx` navigates to the person page by setting an input's value and dispatching a synthetic event; the chain callback passes a claim id into that person search.
- `window.location.reload()` is called at `main.tsx:75`, `tree-studio.tsx:559`, `gedcom-studio-modal.tsx:286` and `error-boundary.tsx:41`.
- `StaticFiles(html=True)` serves `index.html` only at `/`, so a hash URL reloads today and a history URL would 404.
- `web/node_modules` has the toolchain; jsdom and testing-library are not installed. `web/vite.config.ts` has no test section; SSR tests run under node.
- `docs/ui.md` and the `app-shell-ui` spec are the contract: the browser computes nothing, holds no verdict and never accepts the band floor.

## Goals / Non-Goals

**Goals:** one route table, one person context, one cache, mounted-on-demand sections, accessible dialogs, centralized bilingual strings, and an interaction harness - each stage shippable on its own.

**Non-Goals:** a server person-search endpoint (Track C, C-Picker), researcher behavior, A2UI, and the consumer-aesthetic redesign. No backend behavior changes.

## Decisions

### Routing: hash, hand-rolled matcher

- Route table (exact strings; segments parsed from `location.hash.slice(1)`):
  `#/arbol/tree` (default), `#/arbol/timeline`, `#/arbol/map`, `#/investigacion/deep-research`, `#/investigacion/research`, `#/investigacion/sources`, `#/investigacion/discovery`, `#/documentos/ingest`, `#/decisiones/review`, `#/decisiones/coherence`, `#/estado/ai-status`, `#/estado/dashboard`, `#/person/:id`, `#/claim/:id`.
- An unknown hash renders the default without rewriting the URL. An unknown person or claim id renders a not-found state inside that route.
- Navigation pushes (`location.hash = route`); person-context updates from a view use `history.replaceState` so back does not fill with context changes.
- The person route is a page; when a person is selected from within a destination, views read the shared context and the destination stays where it was. The person page is reached from the context's "open" action.
- Alternatives: `react-router` (rejected: a dependency for 14 static routes), history mode (rejected: `StaticFiles` 404s on reload; needs a catch-all and a bookmark migration later).

### Workspace store: vanilla store bound with `useSyncExternalStore`

- `web/src/lib/workspace-store.ts` exports `createWorkspaceStore()` returning `{ getState, subscribe, dispatch }`; a pure reducer (`workspaceReducer`) is tested in node without React.
- State: `{ route, person: { id, label } | null, recentPersons, aiStatus, cache }`.
- Actions: `navigate(route)`, `selectPerson(id, label)`, `clearPerson()`, `setAiStatus(status)`, `invalidate(prefix)`, `fetchResource(key, loader)`.
- Cache key: `resource` plus stable params, for example `person:PER-1`, `tree:active`, `coverage:100`, `packs:sources:AR`, `review:queue`. `fetchResource` deduplicates an in-flight key and stores `{status, data, error, fetchedAt}`.
- Invalidation: tree switch → `tree:`, `coverage:`, `person:`, `review:`; review decision → `review:`, `coverage:`; GEDCOM import → all; person edit → `person:<id>`, `tree:`.
- Eviction: LRU, 100 entries. No cache persistence.
- `recentPersons` persists in `localStorage` under the versioned key `gp.recentPersons.v1`.
- The people directory comes from the active tree read (`GET /api/tree/{id}`) plus recent persons, not from `GET /api/coverage`. Coverage stays a reporting read and may rank suggestions.
- Alternative: React context plus reducer (rejected: subscription granularity and hard pure testing); TanStack Query (rejected: a dependency for one cache).

### Mount boundaries

- A `DestinationRouter` switches on the route and renders one destination component per route. Destinations are `React.lazy` with a Suspense fallback, so only the active section mounts.
- One error boundary per destination. The person and claim routes get their own boundary.
- Rule: a view fetches only from its own effects while mounted; shared reads go through the store, never from a panel's mount effect.

### Person control

- One `PersonCombobox` in the header, fed by the directory and recent persons, keyboard operable, with an "open person page" action.
- Panels that need a person receive `personId` and a label through props from the context; their local `<select>`s are deleted as each panel is migrated.

### Claim navigation

- `onOpenChain(claimId)` navigates to `#/claim/:id`, which renders the existing `chain-panel` for that claim. The claim id never enters a person search.
- If `chain-panel` cannot accept a claim id as a prop, the route wrapper reads `GET /api/claims/{id}/chain` through the store and passes the result down.

### Dialogs

- One `Dialog` component built on the native `<dialog>` element with `showModal()`: the browser provides the modal role, focus containment and Escape. The wrapper restores focus to the trigger on close and renders a title, body and actions.
- `ConfirmDialog` replaces `window.confirm`/`alert` at `profile-drawer.tsx:137,145,154,161` and `custom-sources-panel.tsx:79`.
- Alternatives: custom div plus a hand-written focus trap (rejected: more code, more bugs).

### Interaction harness

- Dev dependencies: `jsdom`, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`.
- `web/vite.config.ts` gets `test: { setupFiles: ["./src/test-setup.ts"], environmentMatchGlobs: [["src/**/*.interaction.test.tsx", "jsdom"]] }`, so existing SSR tests stay on node. `src/test-setup.ts` imports `@testing-library/jest-dom/vitest`.
- Naming rule: interaction tests use `*.interaction.test.tsx`; static markup tests keep `*.test.tsx`.

### Bilingual strings

- `web/src/lib/i18n.ts`: `type Locale = "es" | "en"`; `catalog: Record<string, { es: string; en: string }>`; `t(key, params?)`; a `LocaleProvider` and `useLocale()`.
- Locale source: `localStorage("gp.locale")`, else `navigator.language` starting with `es` → `es`, otherwise `en`. An override lives in the Estado destination.
- A unit test asserts every catalog key has both locales and that no component imports raw user-facing literals (enforced by review until a lint rule exists).
- Migration is per screen when a screen is touched; the shell and the five destinations are migrated in this change.

### Mechanical fixes

- Reload sites: `main.tsx:75` → `dispatch(invalidate(...))` plus refetch; `tree-studio.tsx:559` → same; `gedcom-studio-modal.tsx:286` → same. `error-boundary.tsx:41` stays.
- `--border` is defined in `:root` as `var(--rule)`.
- The four duplicated selectors are scoped instead of deleted: `.timeline-card .card-top-bar`, `.timeline-card .modal-header`, `.timeline-card .modal-actions`, `.timeline-card .drawer-header` (the later definitions belong to the timeline/chain overlays).
- Empty catches become visible error state through a shared `ErrorBanner`; the list of sites is fixed in `tasks.md`.

## Risks / Trade-offs

- [Lazy mounting loses cross-panel state] → the store holds the shared state first; panels are migrated in stage 3, and the e2e suite is updated in the same stage.
- [The selector-coupled e2e suite breaks] → migrate to roles and accessible names before lazy mounting; keep one deep-link reload test.
- [Bilingual migration stalls] → catalog and locale context land with the shell; each touched screen migrates; untranslated screens keep their current text.
- [Hash URLs are ugly and change later] → accepted; reversal to history is a documented Medium-cost move.
- [Panel ownership conflicts with `add-research-runs`] → that change's task 3.2 lands first; this change touches the panel after.
- [A claim route duplicates the chain panel] → reuse `chain-panel`; the route is a wrapper.

## Migration Plan

Stages are independently shippable: (1) store and mechanical fixes, (2) harness, (3) IA/routes/lazy mount/locale, (4) dialogs. Each stage deploys as a new `web/dist`; rollback is redeploying the previous build. The only persisted client state is the versioned `gp.recentPersons.v1` and `gp.locale` keys, so a rollback reads old-format state safely. No backend migration.
