# Proposal: backfill privacy, report and workspace capability specs

## Why

Sharing is the part of the product that can hurt someone: an export that leaks a living person,
a report that overstates a conclusion, a browser route that decides what only a human may
decide. SPEC §12 keeps those rules as prose, and `docs/ui.md` calls itself the contract for the
browser layer without being an OpenSpec spec. This batch homes all three.

## What Changes

- Add capability spec `privacy-export` (tri-state living judgement, redaction, default-redacted
  export, subject access, retirement instead of deletion).
- Add capability spec `reports` (proof argument from the chain only, redaction, print output).
- Add capability spec `app-shell-ui` (loopback host, no verdict in the browser, one connection
  per request, read budget).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 4)

| SPEC section | Disposition |
|---|---|
| §4 Privacy fields (`living: bool \| unknown`, overridable) | Requirements in `privacy-export` |
| §12 Never export living persons, tombstone rather than delete | Requirements in `privacy-export` |
| §13 deterministic read budget | Requirement in `app-shell-ui` |
| §9 Project structure (app/ routes and views) | Requirements in `app-shell-ui` |
| §12 "Ask first" and process boundaries | Stay in `AGENTS.md`; not capability behavior |

## Impact

- Affected specs: `privacy-export`, `reports`, `app-shell-ui` (new).
- Affected code: none.
- Retires nothing yet; the final batch deletes `SPEC.md` and `CAPABILITY-MAP.md`.
