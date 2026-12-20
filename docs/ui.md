# The workspace: what `gpro serve` shows and what it never decides

SPEC §9. The browser layer is a reader. Every number on screen comes from the same function the
CLI calls, and no route, component or panel contains adjudication logic. This document is the
contract for that layer.

## Starting it

```bash
uv run gpro serve --db data/genealogy.db            # 127.0.0.1:8765
uv run gpro serve --db data/genealogy.db --port 8766 --reload
```

- Loopback by default. The server binds `127.0.0.1`; nothing here turns a family tree into a
  public endpoint.
- The database is migrated at app construction, the same idempotent path as `gpro db init`, so a
  fresh clone served without an explicit init still answers with the current schema.
- If `web/dist` has not been built, the API answers alone and the server says so on stderr. That is
  a supported state, not a broken one: SPEC §1 requires the tool to work with no UI at all.

## Routes

| Route | Backed by | Notes |
|---|---|---|
| `GET /api/health` | `app/main.py` | version + database path |
| `GET /api/archive/providers` | `providers/registry.py` | registered sources and ToS/access metadata |
| `POST /api/archive/{provider}/search`, `GET /api/archive/{provider}/record` | provider registry | normalized discovery only; no claim/evidence writes |
| `POST /api/identity/merge-candidates`, `GET /api/identity/merge-candidates/queue` | `identity/queue.py` | score from observed signals; pending candidates only |
| `POST /api/identity/merge-candidates/{id}/confirm`, `/reject` | `identity/queue.py` | human decision, provenance-recorded; never auto-merges people |
| `GET /api/review/queue`, `GET /api/review/queue/{id}` | `review/queue.py` | read |
| `POST /api/review/{id}/accept`, `POST /api/review/{id}/reject` | `review/queue.py` | the only review decisions |
| `POST /api/conflicts/scan` | `app/conflict_view.py` | files the disagreements the corpus already contains |
| `GET /api/claims/{id}/chain` | `app/chain_view.py` | verdict, witnesses, media, conflicts, calculation, trail, gaps |
| `GET /api/tree/{id}`, `GET /api/person/{id}` | `app/tree_view.py`, `app/person_page.py` | tree + chronology in one call |
| `GET /api/persons?q=&limit=` | `storage/repositories.py` (`PersonRepository.list_live`) | live people directory for the shell picker and tree focus selector; never coverage |
| `GET /api/conflicts` | `app/conflict_view.py` | filed disagreements, each side with its documents |
| `GET /api/coverage?limit=20` | `app/coverage_view.py` | headline counts + ranked gaps |

| `GET /api/ai/status?backend=lmstudio|strata` | `ai/backends.py` via `app/routes/ai.py` | what the model server demonstrated, cached; a down server is a 200 with a reason, never an error |
| `GET /api/persons/{id}/report` | `app/report_view.py` via `app/routes/report.py` | the printable person report: HTML with print CSS, no percentage |
| `GET /api/claims/{id}/argument` | `app/report_view.py` via `app/routes/report.py` | the proof argument for one conclusion, redacted for living people |
| `GET /api/export/gedcom` | `app/export_view.py` via `app/routes/export.py` | GEDCOM download, living-person redaction on by default; `?include_living=true` writes the full record and names the rule it bent |
| `GET /api/persons/{id}/dossier` | `app/data_export.py` via `app/routes/export.py` | GDPR Art. 15 subject access: every live and retired row about that person, plus the audit trail |

Two structural rules hold across all of them:

1. **No route computes a verdict.** Review routes call `review.queue`; chain, tree and conflict
   routes call the view modules the CLI calls. There is no second path to `proposed_evidence` that
   could bypass the actor guard.
2. **The band floor is not a query parameter.** It comes from the policy object. A client that
   could set it could lower the bar (ADR-017).

Errors map straight onto the exception types the repositories and the queue already raise
(`app/errors.py`): 404 not found, 409 already decided or a repository conflict, 422 a missing
reason or an unacceptable proposal, 400 any other review refusal, 503 engine failure, 500 an
unexpected SQLite error. A refusal the CLI prints and a refusal the browser shows are the same
refusal, with the same sentence.

## Database connections under uvicorn

`app/deps.py` opens one connection per request and closes it at the end of the request. The
connection is created with `same_thread=False`: FastAPI resolves a sync route's dependency on one
worker thread and runs the route body on another, so a connection that refuses to cross that
boundary answers every concurrent request with a 500. That was the dashboard's actual behaviour
before the flag existed, and `tests/integration/test_api_concurrency.py` reproduces it by driving
real uvicorn with concurrent requests. The connection still belongs to one request, is never
shared between requests, and SQLite serialises its use — WAL and foreign-key pragmas unchanged.

## Frontend

`web/src` is a small Vite/React/TypeScript SPA:

- `main.tsx` — the shell: header, the context bar with the one person control and the destination router. It owns no view state beyond the store.
- `lib/workspace-store.ts`, `lib/use-workspace.ts` — one vanilla store (pure reducer) bound to React with `useSyncExternalStore`.
- `lib/workspace-reads.ts` — shared cached reads (`readCoverage`, `readAiStatus`, `readPeople`); the people directory comes from `GET /api/persons`, never coverage.
- `lib/routes.ts` — the route table, the matcher and the parse/format functions. It is the only place that knows the URL shape.
- `lib/tree-layout.ts` — pure vertical generation layout, barycentric ordering and fit-to-viewport math for the tree canvas, covered by `tree-layout.test.ts`.
- `views/destination-router.tsx` — one route, one mounted destination, one error boundary.
- `views/` and `components/` — the destinations and their panels, each with its own test file (SPEC §11's `web/src/views` tier). They render what the store and the API give them; they compute nothing.
- `lib/decisions.ts` — the reviewer's decision guard, kept out of the views so it can be tested without a browser. It enforces two rules the UI cannot break: no reason, no decision; and a rejection carries no corrected value, because rejecting a suggestion endorses nothing.
- `lib/*.format.ts` — presentation helpers only. Each format module except `coverage-format.ts` has its own test file; the coverage panel's component test is where those numbers are rendered.

### Shared person context and tree studio

- The shell loads the live people directory once through the workspace cache and offers exactly one `PersonCombobox` in the context bar. Selecting a person updates the shared store without leaving the current section; the “Open” button pushes `#/person/:id`.
- Section routes auto-select the first directory person when none is selected, so timeline, map, deep research and document ingest are usable immediately. Those views show the selected person’s label rather than a raw id.
- The tree studio receives the shared directory and selected person, syncs card/focus selection back to the store, and lays generations out top-to-bottom with `lib/tree-layout.ts`. Ancestors sit above descendants, cards never overlap, and the view fits to the viewport on load with zoom, fit and pan controls. A legend names the confidence-band line colours, dashed unsupported links and witness-count buttons; each witness button opens its provenance chain.
- The person inspector (`profile-drawer.tsx`) has Overview, Family and Edit tabs. Overview shows vitals, the server’s living status and reason, timeline/conflict counts, and shortcuts to the person’s timeline, map, deep research, document ingest, full person page and printable report. Family holds relationships, unlink confirmations and the single add-relative flow; Edit holds the existing core-field form.
- The coverage dashboard adds a research workflow guide with links to review, ingest, coherence, tree and the selected person’s research views. `CoveragePanel` itself stays decision-free: no buttons, inputs or percentages.
- Legacy panels outside the shell, tree studio and inspector (chain, conflicts, coverage, review card, tree/timeline panels, living wording, AI status, deep research, GEDCOM import, document ingest, consistency, custom sources, person page and queues) render their chrome from the same catalog in Spanish and English. Format helpers accept an optional locale with an English default; server-provided prose stays verbatim.
- The Playwright browser-path fixture uses a temporary settings home with the first-run wizard already skipped, so the e2e suite tests the workspace without touching the developer’s local settings.

### Routes

The hash is the state contract. The default is `#/arbol/tree`; an unknown hash renders the default without rewriting the URL. Every route in this table exists in `routes.ts`, and `lib/docs-routes.test.ts` reads this table to keep the two in sync.

| Route | Destination | Section |
|---|---|---|
| `#/arbol/tree` | Árbol | tree (default) |
| `#/arbol/timeline` | Árbol | timeline |
| `#/arbol/world-map` | Árbol | world map |
| `#/investigacion/deep-research` | Investigación | deep research |
| `#/investigacion/research` | Investigación | search / GraphRAG |
| `#/investigacion/sources` | Investigación | sources and archives |
| `#/investigacion/discovery` | Investigación | archive discovery |
| `#/documentos/ingest` | Documentos | document ingest |
| `#/decisiones/review` | Decisiones | review and identity queues |
| `#/decisiones/coherence` | Decisiones | coherence and alerts |
| `#/estado/ai-status` | Estado | model server |
| `#/estado/dashboard` | Estado | coverage dashboard |
| `#/person/:id` | Ficha | the person page |
| `#/claim/:id` | Claim | the chain for one claim |

Navigation pushes (`location.hash = route`); a context update from a view uses `history.replaceState`, so back does not fill with person selections.

### The person context

One store owns the selection, and one control edits it:

- `person: { id, label } | null` and `recentPersons` (persisted under `gp.recentPersons.v1`) are shared by every view.
- The people directory is the active tree read plus recent persons. `GET /api/coverage` is a reporting read and never the directory.
- Exactly one `PersonCombobox` exists, in the shell. Panels receive `personId` and a label through props; they do not build their own `<select>`.
- AI status has one owner too: views read it from the shell and never probe it on mount.

### Frontend ownership rules

1. The URL owns the route; `hashchange` covers clicks, reload and back/forward.
2. Only the section for the current route mounts, and a view fetches only from its own effects while mounted. Shared reads go through the store (`fetchResource` dedupes an in-flight key).
3. A refresh is cache invalidation plus refetch. The only full reload left is the error boundary's unrecoverable case.
4. Navigation passes typed targets through the shell; nothing reaches into the DOM. A claim id opens `#/claim/:id`, never a person search.
5. Modal UI uses `components/dialog.tsx` (native `<dialog>`, focus restore); destructive confirmation never uses `confirm` or `alert`.
6. Every failed request renders an error state. An empty `catch` is a bug.
7. User-facing strings come from `lib/i18n.ts`; a component does not hardcode text.

Presentation rules that come straight from SPEC §6 and §9:

- Coverage is reported as counts and gaps, never as a percentage or a proof score.
- A tree line shows a **witness count**, not a percentage. `evidence_count` is the number of
  extracts behind the line.
- Confidence is shown as a band word (`proven`, `highly_likely`, …), never as "87% sure".
- Dashed edges mean the link exists but does not clear the band floor; when rival parents are
  asserted, the caveat names the rivals rather than silently dropping the weaker one.

## What the browser does not have

No independent state machine. The SPA has no notion of "accepted" beyond what the server returned,
no local scoring, no cached verdict. If the API says a conclusion is not proven, the panel shows
the failed gate conditions verbatim.
