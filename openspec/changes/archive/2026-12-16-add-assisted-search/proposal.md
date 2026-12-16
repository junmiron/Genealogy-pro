# Proposal

## Why

CEMLA, the main source for arrivals in Argentina, asks for a captcha before every search. Today the user leaves the app, types the search, solves the captcha and copies the table back.

## What Changes

- From a queue item, the app drives its own browser: it fills the search, shows the captcha in the app, sends the user's answer into that same session and reads the results.
- A challenge that cannot be shown as a picture is handed to the user in a visible browser window.
- Results go through the same readers and review queue as pasted ones.
- The captcha and candidate cards are described by the server and drawn with A2UI.
- It runs only where the source's access profile permits it. If CEMLA's profile does not, it stays paste-only and the code is exercised on test pages.

## Capabilities

### New Capabilities
- `assisted-search`: a user-started search in an app-controlled browser, with the user handling any captcha.

### Modified Capabilities
- None.

## Impact

- Code: new `providers/recipes/`, a session manager and routes in `app/`, a card component in `web/`.
- Dependencies: optional extra `assisted` with Playwright (today a dev dependency only) and `@a2ui/react` in `web/`.
- Depends on `add-source-access-audit` and `add-research-runs`.
