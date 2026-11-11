# ADR-032 — GDPR erasure is a tombstone, not a DELETE

Status: accepted (Task 2.2, SPEC §6 rules 4 and 3, SPEC §12). Ratified 2026-11-10.

Code: `src/genealogy_pro/app/erasure.py`, `src/genealogy_pro/app/data_export.py`,
`src/genealogy_pro/app/privacy_commands.py`, `src/genealogy_pro/app/routes/export.py`,
`tests/integration/test_privacy_cli.py`, `tests/integration/test_privacy_report_failure_paths.py`.

## Context

GDPR Article 17 says the data subject can ask for their data to be erased. This database is a
research record: every row is part of a provenance chain, and the audit trail is the thing that makes
a conclusion re-checkable years later. Deleting rows breaks that in three ways:

- `ON DELETE RESTRICT` is deliberate (ADR-001). A person referenced by a claim cannot vanish without
  orphaning the claim or the FK refusing the write.
- SPEC §6 rule 4: nothing live may depend on a retired record. A delete leaves no marker for the
  dependents to have been retired alongside it.
- SPEC §12: backups are byte-deterministic archives of rows. An erased row cannot be restored, and
  a restore that silently re-introduces a person the subject asked to remove is worse than the
  deletion.

The alternative is a tombstone: `tombstoned_at` plus a provenance entry naming the reason and the
actor. Every read path already filters on it.

## Decision

**Erasure retires, in one transaction, in dependency order.**

`erase_person(conn, person_id, reason=..., actor=...)`:

1. Refuses a retired or missing person before opening a transaction.
2. Retires every live claim about the person, then every live media link, name variant,
   contradiction and queued proposal, then the person row itself. Dependents first: retiring the
   person while a live conclusion still points at them is the exact state SPEC §6 rule 4 forbids.
3. Writes one audit entry per retired row, each carrying the same reason, actor and timestamp, in
   the same transaction as the rows (`_Audit` bundles the three so a call cannot drop one).
4. Commits only if it opened the transaction. A caller already inside one keeps control of commit
   and rollback; the tool does not commit someone else's work.

`--dry-run` prints the scope without writing: how many claims, links, variants, contradictions and
proposals would be retired. That is the step a data subject should see before a controller acts.

## Consequences

- The Art. 15 dossier (`gpro privacy export <id>`, `GET /api/persons/{id}/dossier`) includes retired
  rows on purpose. Erasure is reversible only by a human decision, and the controller cannot answer
  "what do you hold about me?" while hiding the retirement.
- No undo command exists. Undoing an erasure means un-tombstoning rows by hand, and the audit trail
  makes that a deliberate act rather than an accident.
- Backups still contain the retired rows. A subject who wants bytes gone needs a different policy
  (archive purge), which is not what "the research record must survive" allows; the tombstone is the
  honest middle and the audit trail states it.
- Reports, tree reads, chains and exports all refuse retired people because they already filter on
  `tombstoned_at`; nothing new had to be wired, which is why acceptance 4b is a test that the *old*
  read paths refuse the erased person, not a test of a new one.
