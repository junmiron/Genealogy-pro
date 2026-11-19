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

- `main.tsx` — shell: dashboard, archive discovery, person page, transcription review and identity review queues.
- `views/` — `dashboard.tsx`, `archive-discovery.tsx`, `person-page.tsx`, `review-queue.tsx`, `identity-queue.tsx`, each with its own test file
  (SPEC §11's `web/src/views` tier). Views fetch and render; they compute nothing, and the tests
  assert exactly that: before a read there is no tree, no gap list, no decision button and no
  percentage on screen.
- `components/` — `tree-panel`, `timeline-panel`, `chain-panel`, `conflicts-panel`,
  `coverage-panel`, `proposal-card`, each with its own test file.
- `lib/decisions.ts` — the reviewer's decision guard, kept out of the views so it can be tested
  without a browser. It enforces two rules the UI cannot break: no reason, no decision; and a
  rejection carries no corrected value, because rejecting a suggestion endorses nothing.
- `lib/*.format.ts` — presentation helpers only. Each format module except `coverage-format.ts`
  has its own test file; the coverage panel's component test is where those numbers are rendered.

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
