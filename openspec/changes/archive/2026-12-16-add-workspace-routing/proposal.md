# Proposal

## Why

The workspace is a single long page: eleven peer tabs scroll to thirteen always-mounted sections that all fetch on load, there is no URL state, navigation reaches into the DOM, refresh means a full page reload, and a person is identified three different ways. The complaint "not user friendly" traces to a missing shell contract, not to styling. One expert working locally needs a workspace that keeps the current person and task in view and can be driven from the keyboard.

## What Changes

- A URL-addressable shell: five destinations plus a person route, hash routing first, back/forward, deep links, one route per section with only the active section mounted.
- One shared person context (person id, label, people directory, AI status) owned by a shell provider; one person control; person pickers stop using the coverage report as the directory.
- One keyed server cache; a tree switch or a review decision invalidates instead of reloading the page. The error boundary keeps its reload.
- Navigation stops reaching into the DOM; claim ids open the claim surface, never the person search.
- One dialog primitive with focus trap and Escape, and in-app confirmation replacing native `confirm`/`alert`.
- A bilingual string catalog with a locale context and one glossary.
- An interaction test harness (jsdom, testing-library) beside the existing SSR tests; the Playwright suite is adapted to the routes.
- Visible error states replace empty `catch` blocks; the undefined `--border` token and the four duplicated selectors are fixed.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `app-shell-ui`: every view is URL-addressable and mounted on demand; one shared person context and one person control; no reload-based refresh outside the error boundary; dialogs are accessible; failures are visible; the interface is bilingual.

## Impact

- Code: `web/src/main.tsx`, `web/src/components/workspace-header.tsx`, `web/src/lib/*`, `web/src/views/*`, `web/src/components/*`, `web/src/styles.css`, `web/src/lib/api.ts`, `web/package.json`, `web/vite.config.ts`, `docs/ui.md`.
- Dependencies: dev-only jsdom, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`.
- Backend: no behavior change. No new API route in this change.
- In flight: `add-research-runs` task 3.2 owns `deep-research-panel.tsx` first; this change touches that panel only after it merges.
