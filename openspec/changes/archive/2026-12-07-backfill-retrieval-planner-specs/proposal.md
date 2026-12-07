# Proposal: backfill retrieval and planner capability specs

## Why

"Ask the family tree a question" is the M4 promise, and it rests on two behaviors that are
invisible when they work and dangerous when they do not: retrieval that answers inside the
loaded model's window, and a planner whose plan is a deterministic function of the question.
SPEC §13's retrieval budget and §6's token rules are their only statement today.

## What Changes

- Add capability spec `graphrag-retrieval` (hybrid lexical/vector search, budget disclosure in
  the result, refusal instead of guessing, optional vectors).
- Add capability spec `research-planner` (deterministic plan shape, identical plan per
  question, atomic resumable sessions, gap report against observed evidence).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 6)

| SPEC section | Disposition |
|---|---|
| §6 Token budgeting, determinism, cited answers | Requirements in `graphrag-retrieval` (the citation guard itself lives in `model-bridge`) |
| §13 hybrid retrieval and cited answer budget | Requirement in `graphrag-retrieval` |
| CAPABILITY-MAP `research-planner` row (deterministic tasks, gap detection, resumable sessions) | Requirements in `research-planner` |
| CAPABILITY-MAP `graphrag-retrieval` row (refuse-to-answer gate) | Requirement in `graphrag-retrieval` |

## Impact

- Affected specs: `graphrag-retrieval`, `research-planner` (new).
- Affected code: none.
- Retires nothing yet; the final batch deletes `SPEC.md` and `CAPABILITY-MAP.md`.
