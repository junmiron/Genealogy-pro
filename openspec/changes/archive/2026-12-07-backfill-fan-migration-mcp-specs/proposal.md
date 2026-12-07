# Proposal: backfill FAN, migration and MCP capability specs

## Why

The specialist surfaces — FAN analysis, corridor work and the read-only MCP tools — are shipped
and covered by tests, but their contracts exist only in module READMEs, which the source-of-truth
table ranks as context rather than behavior. This is the last backfill batch before the monolith
can be retired.

## What Changes

- Add capability spec `fan-analysis` (associate roles only, repetition score, ego network and
  communities, read-only).
- Add capability spec `migration-analysis` (corridors, chain clusters, person timeline, local
  gazetteer, map rows).
- Add capability spec `mcp-server` (four read-only tools, JSON-RPC rules, no writes).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 7)

| SPEC section | Disposition |
|---|---|
| CAPABILITY-MAP `fan-analysis` row | Requirements in `fan-analysis` |
| CAPABILITY-MAP `migration-analysis` row | Requirements in `migration-analysis` |
| CAPABILITY-MAP `mcp-server` row | Requirements in `mcp-server` |
| SPEC §12 read boundaries for the MCP layer | Requirement in `mcp-server` |

## Impact

- Affected specs: `fan-analysis`, `migration-analysis`, `mcp-server` (new).
- Affected code: none.
- After this batch every SPEC §1-§15 section has a capability home; the final batch deletes
  `SPEC.md` and `CAPABILITY-MAP.md`.
