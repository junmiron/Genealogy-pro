# ADR-007 — store when a document was created or published

**Status:** Accepted · **Date:** 2026-10-25 (approved by the user before writing) · **Tasks:** 1.2 prerequisite
**Spec:** §5 (`event_proximity`), §12 reference implementation, which already names the field
`e.created_or_published` · **Code:** `storage/migrations/0004_source_record_date.sql`,
`domain/entities.py` (`Source.created_or_published`), `storage/repositories.py` (`SourceRepository`)

## Context

SPEC §5 builds a confidence score from five components. Four of them were computable from the M0
schema. The fifth, `event_proximity`, measures how close a record stands to the event it reports —
the reason an 1884 baptismal register outranks a 1950 family notebook — and nothing in migrations
0001–0003 recorded when a document was created or published.

That is not a missing nicety, it is arithmetic. SPEC §5 scores an unknown date at 0.40, so with every
source unknown the best score any claim could reach in any database was:

```
30·1 + 25·1 + 20·1 + 15·1 + 10·0.4 = 94   -> band `highly_likely`
```

`PROVEN` needs 95 (ADR-004). So the proof standard this project exists to enforce was unreachable by
construction: `change_status(PROVEN)` would have refused every claim, forever, in every file. The gap
surfaced while starting Task 1.2 — before any user data existed, which is the cheapest moment it will
ever cost to fix.

## Decision

- **`source.created_or_published TEXT`, nullable, added by migration 0004.** Additive and unconstrained;
  no backfill of any kind (see alternatives).
- **It lives on `source`, not `evidence`.** Contemporaneity is a property of the document. SPEC §12's
  pseudocode writes `e.created_or_published` while iterating supporting documents, and in this schema a
  quotation inherits its document — one home means two quotations from the same register page cannot
  disagree about when that page was written.
- **A raw genealogical string, parsed by `normalization/dates.py`.** The same contract as
  `claim.event_date`: "1884", "ABT 1852", whatever the document says. No CHECK and no NOT NULL, because a
  date nobody can read yet must stay unread rather than become a confident year.
- **NULL means "nobody has stated it"**, and scores as unknown (0.40). It is never derived from
  `retrieved_at` or `created_at`.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Use `source.retrieved_at` | Measures when *we* looked at the document. A 2026 download of an 1884 register is 142 years from the event, so every source still scores 0.40 and the gate stays unreachable — except now the number looks computed. The worst option: it turns a missing fact into a wrong one with a plausible story attached. |
| Use `evidence.created_at` (row insert time) | Same defect, plus re-importing a file would change scores: the identical document would be more or less contemporary depending on when someone typed it in. |
| Drop `event_proximity` from the policy | Deletes 10 points of real signal and forces SPEC §5's weights to be renumbered, to solve what one nullable column solves. |
| Put the date on `evidence`, per quotation | Two quotations from one register could carry different dates, so one document would score two proximities; GEDCOM does not supply a creation date at that level either. |
| Backfill by mining years out of citation text | A date nobody asserted, scored as contemporaneity — the fabricated-evidence failure SPEC §12 forbids. Rows stay NULL until a researcher states it or Task 1.5 reads `SOUR > PUBL` / `DATA > DATE`. |

## Consequences

- **`PROVEN` becomes reachable.** With a stated date the ceiling is 100; with none it stays 94, and from
  Task 1.2 onward the breakdown says which component capped it instead of leaving a researcher to
  wonder why nothing is ever proven.
- **Import now has a job**: fill this field where GEDCOM carries it (Task 1.5). Until then imported
  sources score unknown on proximity — honest, and worth up to six points they are not getting.
- **Two tests had pinned "the latest migration is 3".** `test_storage_engine.py` bumped per its own
  documented convention; the FTS upgrade test now derives the pending set from `default_migrations()`,
  because naming `[3]` would fail on any future migration for reasons unrelated to search.
- **Verified, not assumed:** the upgrade path is tested from a pre-0004 database whose existing rows
  read back NULL — the schema gains a place to state a fact and invents none.
