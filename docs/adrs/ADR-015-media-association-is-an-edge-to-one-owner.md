# ADR-015 — media association is an edge to exactly one owner

**Status:** Accepted (schema change put to the user and approved 2026-10-30 as part of Task 1.7) ·
**Date:** 2026-10-30 · **Task:** 1.7 (manual capture), slice 1
**Spec:** §4 (“Remote media”; entities), §12 (ask-first on any schema change) ·
**Code:** `storage/migrations/0007_media_association.sql`, `domain/entities.py` (`MediaLink`),
`storage/repositories.py` (`MediaLinkRepository`, `PersonRepository.tombstone`),
`domain/ids.py` (`MEDIA_LINK = "MLK"`)

## Context

The observed MyHeritage export carries 30 inline `OBJE` blocks under `INDI` records: the file
states whose photograph each one is. The importer stored the media rows and dropped that saying,
because no table could hold it — 30 photos pointing at nobody (mapping doc §0/§11, “deferred to
Task 1.7”). Manual capture (Task 1.7) makes the same demand from the other side: a scanned note
enters with an owner, not as an orphan file.

The shape was genuinely open. A media object can legitimately belong to two people at once, and a
wedding photograph belongs to a *marriage* — which in this domain is a `Claim`, not a person.

## Decision

**A `media_link` table: one row connecting one media object to exactly one owner, where the owner
is a live `person` or a live `claim`.** Two people in one photograph are two links.

- **Exactly one owner is enforced three ways**, in the pattern the schema already uses for
  contradiction resolutions: a SQL `CHECK ((person_id IS NULL) <> (claim_id IS NULL))`, a
  matching rule in `MediaLink.__post_init__`, and `_require` guards for live parties in
  `MediaLinkRepository.ensure`.
- **Owners are typed columns with foreign keys, not a `(subject_kind, subject_id)` pair.** A
  free-text subject has no foreign key: a typo’d id is a link that silently attaches to nothing,
  which is the fail-open this table exists to close. A future owner kind (a source, say) arrives
  as a new migration — a schema decision, which is what §12 already makes association changes.
- **`role` stays free TEXT** — like `claim_role.role` (0001) — because “depicts”, “commemorates”
  and whatever Galicia’s record vocabulary adds belong to the caller and to packs (SPEC §7), not
  to a CHECK that would make every new word a migration.
- **One live link per `(media, owner, role)`, case-insensitive on the role**, enforced by a
  COALESCE-sentinel unique index (the `jurisdiction_assertion` precedent: plain UNIQUE treats NULL
  owners as distinct). The tombstone timestamp is part of the index key, so retiring a link and
  re-linking later — research, not a bug — never collides with its own history.
- **Writes go through `MediaLinkRepository`, one audit entry each** (`CREATED`/`TOMBSTONED`);
  `ensure` returns `None` on a duplicate so the importer can re-link on every pass for free
  (slice 3). Detaching is a tombstone: the row stays and says when it stopped standing.
- **Retiring a person is blocked while live links name them** — added to the dependents count in
  `PersonRepository.tombstone`, the same rule that already guards live claims.

## Alternatives considered

- **A `person_id` column on `media_object`.** Rejected: one photograph of a couple belongs to two
  people, and a wedding photo belongs to neither alone; “last one wins” is the overwrite this
  project forbids.
- **Polymorphic `owner_kind` + `owner_id` TEXT.** Rejected: no foreign key can reach it, so every
  typo becomes a permanently invisible association — fail open, silently.
- **Re-keying media identity instead of linking** (one media row per person). Rejected: it stores
  the same bytes’ URL many times as many objects, so the library says there are thirty photos
  where there is one.
- **Association at capture time only, leaving the imported 30 unlinked.** Rejected: the file
  already states the association; dropping it is the silent data loss SPEC §12 names.

## Consequences

- Inline `OBJE` blocks under `INDI`/`FAM` can be re-linked on import (Task 1.7 slice 3); a
  re-import reuses links exactly like every other row, because `ensure` is a no-op on the pair.
- Inline media under `SOUR` records stays unlinked — a source is not a person or a claim. Named
  gap, not a silent one: it surfaces in the import report’s counts, and a `source` owner column
  would be a fresh §12 decision, not a stray migration.
- `lower(role)` dedupe means two roles differing only in case are one link; roles are vocabulary,
  so callers will converge on lowercase as packs define the words.
- `backup`/`restore` carry `media_link` with no change: it is an ordinary record table, and the
  restore’s foreign-key check is exactly the guard you would want after a partial restore.
