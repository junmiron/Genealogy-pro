# Design

## Context

See `proposal.md`. The app is a local FastAPI server with a React 18 front end, used by one person. An iframe of the source would not work: the app cannot read another site's frame, and its cookies are not shared with an automated session.

## Goals / Non-Goals

**Goals:** CEMLA end to end, on a path a second source can reuse.

**Non-Goals:** streaming the browser into the app, a model that browses freely, captcha solving, unattended searches, and recipes for other sources.

## Decisions

- **One recipe per source** in `providers/recipes/`: open, fill, detect challenge, submit, classify the page (`results`, `no_results`, `challenge`, `blocked`, `unrecognized`), extract rows. Alternative: Playwright MCP or a browsing agent. Rejected: harder to test and open to instructions planted in pages.
- **Rows as text.** The recipe emits the table header and rows tab-separated, so `parse_arrivals` reads them unchanged. CEMLA columns: Apellido, Nombre, Edad, Estado Civil, Nacionalidad, Lugar de Nacimiento, Profesión, Fecha de Arribo, Barco, Puerto.
- **Sessions** live in memory, one at a time, with an unguessable id and a five-minute timeout. Routes bind to localhost like the rest of the app.
- **Captcha relay:** a screenshot of the captcha element only. **Fallback:** a headed window on the same machine, which needs a display (Windows, or WSLg). Streaming frames through CDP is a later option if a window proves awkward.
- **A2UI v0.9** through `@a2ui/react`: the server describes the card (image, text field, buttons) and the browser only draws it and returns the action. The candidate table stays a React component. One adapter module holds all A2UI code so it can be replaced.
- **Fixtures are synthetic** pages modelled on the source's structure, holding invented passengers. No captured real rows are committed.

## Risks / Trade-offs

- [The source rejects automated browsers] → the trial in task 1.2 finds this before the screen is built; the item stays paste-only.
- [The layout changes] → classified `unrecognized`, never "nothing found".
- [`@a2ui/react` image support for data addresses is untested] → check in task 4.1 and serve the image from a session route if needed.

## Migration Plan

Optional extra and one new panel. Removing the extra returns every source to paste-only.

## Open Questions

- Whether CEMLA's profile will permit this (permission or owner decision). It decides whether the live trial runs, not the design.
