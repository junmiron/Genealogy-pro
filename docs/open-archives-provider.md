# Open Archives provider (M3)

Open Archives is the first automated discovery connector in the v1 roadmap because it is free,
public, and does not require an account. The implementation lives in:

- `src/genealogy_pro/providers/base.py` — provider-neutral search and record vocabulary
- `src/genealogy_pro/providers/http.py` — JSON transport, token-bucket rate limiting, short cache
- `src/genealogy_pro/providers/openarchives.py` — Open Archives search/show mapping
- `src/genealogy_pro/providers/registry.py` — provider lookup and free-v1 policy

## Terms of service check

Checked on 2026-11-17 against:

- API index: https://www.openarchieven.nl/api/docs/?lang=en
- Terms/disclaimer: https://www.openarchieven.nl/disclaimer.php?lang=en

Findings recorded in `OpenArchivesProvider.capabilities()`:

- No API key or user account is required for the documented JSON search and show endpoints.
- The API is throttled to four requests per second. The client enforces a token bucket with
  burst size 4 before sending a request.
- The operator asks callers to identify themselves. The client sends:
  `GenealogyPro/0.1 (local-first research app; D:/Code/Genealogy-pro)`.
- The provider is allowed in free-v1 because it is T0/free-no-credentials. Credential-backed or
  HTML-retrieval providers need their own documented ToS review before registration.

## API shape

The connector uses:

- `GET https://api.openarchieven.nl/1.1/records/search.json`
- `GET https://api.openarchieven.nl/1.1/records/show.json`

It does not model the match endpoint yet because search currently rejects birth/death-year filters
rather than silently dropping them. That makes the route gap visible instead of returning a
different, looser query than the one the user asked for.

## Recorded contract fixture

The M3 acceptance fixture is a captured real response pair:

- `tests/fixtures/providers/openarchives/meta.json`
- `tests/fixtures/providers/openarchives/search.json`
- `tests/fixtures/providers/openarchives/show.json`

Captured on 2026-11-17 from the public API with one search request plus one record request. The
fixture is replayed through a fake transport, so the normal gate remains offline.

## Use from the app

```bash
uv run gpro archive providers
uv run gpro archive search "Aurora Núñez" --event-place Cambados --limit 10
uv run gpro archive fetch openarchieven <archive:record-id>
```

The same discovery surface is available at `GET /api/archive/providers`,
`POST /api/archive/openarchieven/search`, and
`GET /api/archive/openarchieven/record?reference=...`. It returns normalized records only; it does
not create claims or evidence. A researcher may cite a result in `gpro merge suggest` with two
local person ids and recorded signal strengths; the queue calculates the normative score and
requires a human decision. Confirmation records a decision but does not merge Person rows.

## Boundary

A provider connector may search, fetch, and normalize. It must not create Claim rows, resolve
person identity, or merge people. Those decisions belong to the evidence engine and the M3
identity-resolution review queue.
