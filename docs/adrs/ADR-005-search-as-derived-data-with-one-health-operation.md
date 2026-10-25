# ADR-005 — Search is derived data with exactly one health operation

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Task:** 0.9
**Spec:** §9 (`storage-sqlite`: FTS5), §11 (reproducible reads) · **Code:** `storage/fts.py`,
`storage/migrations/0003_fts.sql`

## Context

Researchers search by name, by a phrase remembered from a record, and by citation fragments. Two
constraints shape this: text must not be duplicated into a second copy that can drift, and **user input
is untrusted syntax** — SQLite's `MATCH` grammar treats quotes, `*`, `NEAR`, `AND` and parentheses as
operators, so raw input either raises or matches things nobody asked for.

## Decision

Three **external-content FTS5 tables** (`person_fts`, `source_fts`, `evidence_fts`) index the record
tables without storing their text twice, populated by SQL triggers on insert/update/delete. Tokenizer:
`unicode61 remove_diacritics 2`, so `Núñez` and `nunez` are one word in both directions — which is what
Galician and Spanish research needs and what a plain index would not give.

- **Every term becomes a quoted phrase with inner quotes doubled, plus prefix matching** (`_quoted`).
  Input can only ever match text: hostile payloads return zero rows instead of raising or matching
  everything. `seoan` finds `Seoane`.
- **Tombstoned rows stay indexed and are filtered at query time.** Deleting them from the index would
  make a retired person unfindable on purpose; SPEC §4 keeps them, and "show me what I retired" is a
  legitimate question. Liveness comes from the join to the content row, never from index membership.
- **Ranking is bm25 with an id tie-break**, because ties are provable when indexed text is identical and
  an unordered result set changes between runs — which would break SPEC §11's reproducible reads.
- **`rebuild_search_index()` is the only index-health API.** No currency check exists, deliberately.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| `LIKE '%…%'` scans | No accent folding, no ranking, full table scan per keystroke; and "Nunez" simply misses "Núñez". |
| Contentful FTS (index stores its own copy) | Two copies of every name and transcript, free to disagree — the drift this design is meant to avoid. |
| Trigram index now for typo tolerance | Index bloat paid before anyone has measured a need; `remove_diacritics` plus prefix matching covers the mistakes that actually occur in these records. Deferred to its own migration (`0004`) if a corpus earns it. |
| "Index row count equals table row count" as a currency check | **False assurance.** On an external-content FTS5 table, `COUNT(*)` answers from the *content* table: a completely stale index looks perfectly healthy. Measured, not assumed. |
| `INSERT INTO fts(fts) VALUES('integrity-check')` as a health probe | Also false assurance here: it passes on an index whose rows were never added. It checks structure, not membership. |

## Consequences

- A stale index is **repaired by one command**, not reported by a check that cannot fail. That is
  honest: the tool says "rebuild" rather than "verified" about something it did not verify.
- `O'Brien López, Uxía` tokenises to `o | brien | lopez | uxia`, so searching `obrien` finds nothing.
  Accepted for M0 and documented; a tokenizer that keeps apostrophes inside tokens is a pack-level
  question, not an engine one.
- Three tests pin the traps above (`test_row_counts_cannot_tell_a_stale_index_from_a_healthy_one`) so
  nobody re-adds a fake health check believing it works — including me, in six months.
- Search results are read models: they carry no status or band of their own, so a hit cannot imply a
  conclusion the claim has not earned.
