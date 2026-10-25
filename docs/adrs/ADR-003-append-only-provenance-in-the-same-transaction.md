# ADR-003 — Every mutation is logged, append-only, in the same transaction as the row

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Tasks:** 0.6, 0.7
**Spec:** §4 (provenance chain mandatory), §12 (never hide an edit) · **Code:**
`storage/provenance_log.py`, `storage/repositories.py`, `storage/codec.py`, `storage/migrations/`

## Context

A research tool that cannot say *who asserted this, when, and what it replaced* is not auditable —
and this application has an AI layer whose output must never look human-approved (SPEC §12). v3 kept
`updated_at` columns, which record the last change and destroy every earlier one.

## Decision

**One transaction per mutation.** `_Writer._apply()` writes the row *and* its audit entry together; a
test injects an I/O fault between them and asserts neither survives alone. A mutation with no history
is the exact gap this exists to close, so it is not reachable.

**The log is append-only in the database, not only in Python.** Triggers refuse `UPDATE` and `DELETE`
on `provenance_log`: "append-only" has to include the history itself. Each entry carries its
predecessor's hash (`prev_link`, genesis constant at seq 1), so removing, reordering or grafting an
entry breaks every link after it.

**Hashes and payloads both live there.** A hash proves something changed; the full canonical before/
after JSON beside it says what — which is what a provenance inspector has to show.

**`actor_kind` has no default.** An AI suggestion logged as a user action would launder machine output
into human approval (SPEC §12 forbids it outright), so the field cannot be omitted by accident.

**Integrity is enforced below the repositories too.** Blank citation, blank `extracted_text` and blank
name are refused by `CHECK`, so a caller that bypasses repositories still cannot fabricate an evidence
trail; numeric ranges are checked in SQL as well. Vocabulary columns deliberately have **no** CHECK —
`domain/enums.py` is the single source of truth and adding a member must not cost a table rebuild
(ratified by the user before any SQL was written, per SPEC §12).

**Deletes are tombstones**, refused while live dependents exist; retiring a claim before unlinking its
last support is the order that keeps SPEC §4 satisfiable instead of deadlocking. **Unknown stored words
fail closed:** `read_vocabulary` raises rather than guessing, and any unresolved contradiction blocks
`PROVEN`.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| `updated_at` / `edited_by` columns | Keeps only the newest state; "what did this claim say before?" becomes unanswerable, which is a research question. |
| Separate audit database | Introduces a window where the mutation committed and the record of it did not — the failure mode we are preventing. |
| Hashes without payloads | Tamper-evident but unreadable: an inspector could prove damage and explain nothing. |
| Vocabulary `CHECK` constraints in SQL | Two sources of truth for one word list, and every new enum member becomes a migration. |

## Consequences

- Restore must re-verify the chain before committing (ADR-006); a log that arrives unlinkable is
  refused rather than displayed with a warning nobody reads.
- `seq` is excluded from entry hashing because SQLite assigns it on insert: including it would mean
  writing a row and then editing it, which an append-only table must never do.
- Repositories expose **no `update` methods yet.** What may be edited versus superseded depends on the
  M1 review queue; speculative update paths would only add code no test has demanded.
- Any new write path must go through a repository. Writing SQL directly produces data with no audit
  trail — silent, and the one thing this guarantee cannot tolerate.
