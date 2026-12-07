# Proposal: backfill evidence, AI and pack capability specs

## Why

Batch 1 homed the foundation (domain, normalization, storage). The rest of SPEC.md's
behavior still lives only in the monolith: §5's confidence policy, §6's AI contract and
§7's region packs. Those three sections define the rules every conclusion in the product
depends on, and none of them is written down where a change can revise it.

## What Changes

- Add capability spec `evidence-engine` (one policy, deterministic scoring, citation
  quality precedence, the proof gate, witness independence).
- Add capability spec `model-bridge` (provider registry, preflight, read-only guard,
  citation guard, cancellation, budgeting, determinism, AI-optional).
- Add capability spec `region-packs` (declarative packs, per-database binding, refusal
  over repair, universal folding, no pack-driven weight change).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 2)

| SPEC section | Disposition |
|---|---|
| §5 Bands, scoring function, status gate, witness counting, tree-source promotion | Requirements in `evidence-engine` |
| §5 Identity merge bands | Deferred to `identity-resolution` (batch 5) |
| §5 Transcription review bands | Deferred to `transcription-extraction` (batch 3) |
| §6 Endpoint table, hard rules 1-6 | Requirements in `model-bridge` |
| §7 Pack schema, name-variant registry, free-source candidates | Requirements in `region-packs`; the provider catalogue itself is `archive-connectors` (batch 5) |
| §13 Scoring and transcription budgets | Split: scoring budget in `evidence-engine`, transcription cap in `transcription-extraction` (batch 3) |

## Impact

- Affected specs: `evidence-engine`, `model-bridge`, `region-packs` (new).
- Affected code: none.
- Retires nothing yet; the final batch deletes `SPEC.md` and `CAPABILITY-MAP.md`.
