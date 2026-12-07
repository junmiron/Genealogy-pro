# Proposal: backfill discovery and identity capability specs

## Why

Discovery is the one place the product reaches the open internet, and identity resolution is the
one place two people can become one. Both are already shipped, both are bounded by decisions
that only exist in SPEC §5, §8 and the capability map, and neither has a spec a future change
could revise.

## What Changes

- Add capability spec `archive-connectors` (provider contract, free sources only, terms check,
  rate limit and cache, recorded fixtures, no writes from a connector).
- Add capability spec `identity-resolution` (fixed signal weights and bands, source-backed
  candidate, human decision only, never a merge).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 5)

| SPEC section | Disposition |
|---|---|
| §5 Identity merge candidate bands and signal weights | Requirements in `identity-resolution` |
| §8 Archive and merge commands | Surface requirements across the two capabilities |
| §7 Free-source candidates and their ToS findings | Requirements in `archive-connectors` |
| CAPABILITY-MAP decision 4 (no paid or credentialed archive APIs) | Requirement in `archive-connectors` |

## Impact

- Affected specs: `archive-connectors`, `identity-resolution` (new).
- Affected code: none.
- Retires nothing yet; the final batch deletes `SPEC.md` and `CAPABILITY-MAP.md`.
