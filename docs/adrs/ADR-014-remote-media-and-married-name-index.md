# ADR-014 — a remote media object has no hash, and a married name needs its own index

**Status:** Accepted (both options chosen by the user, 2026-10-26: Gap A "use best practices from the
market", Gap B "add `name_variant_fts`") · **Date:** 2026-10-26 · **Task:** 1.5 (GEDCOM importer),
slice 5 prerequisite
**Spec:** §4 (entities; "Remote media"; "Married names are first-class"), §12 (ask-first on any schema
change) · **Code:** `storage/migrations/0006_media_url_and_name_variant_search.sql`,
`storage/fts.py` (`search_name_variants`), `domain/entities.py` (`MediaObject`)

## Context

Two facts the observed MyHeritage export carries could not be stored, both found while planning the
import and written up in `docs/gedcom-domain-mapping.md` §7 before any code existed.

**Gap A.** `media_object.sha256` was `NOT NULL UNIQUE CHECK (length(sha256) = 64)` — a content address,
and a good one for a local file. But the export's 30 OBJE records are `https` URLs with no bytes behind
them, so there was nothing to address: the schema could hold exactly one URL-only object (the second
collides on `UNIQUE`), and the M0 test convention of an all-zeros placeholder is a fabricated hash in a
column documented as identifying content. The choice was between weakening the column's meaning and
admitting that an unfetched object has no hash yet.

**Gap B.** `_MARNM` (9 individuals in the export) lands in `name_variant`, and SPEC §4 requires the
married surname to stay searchable alongside the paternal one — Galician records index a woman under
both. `person_fts` indexes only the person row's own name columns, so the variant table was outside
every index: the row would exist and never be found. That is the silent failure the project exists to
prevent, since "we stored it" and "you can find it" are the same promise to a researcher.

Both are schema changes, so SPEC §12 put them to the user rather than into a commit.

## Decision

**One migration (`0006`), two changes.**

- **`media_object.sha256` becomes nullable** with `CHECK (sha256 IS NULL OR length(sha256) = 64)`.
  NULL means "remote object, no local bytes fetched yet" — the schema's own word for "nobody stated it".
  Identity for such a row comes from `external_ref(_UID)` plus the URL; Task 1.7 writes the real byte
  hash in place when the content is fetched. `UNIQUE` stays and keeps working: SQLite treats NULLs as
  distinct, so two unfetched URLs are two objects, while one fetched image is still one row.
- **The table is rebuilt, not altered.** SQLite cannot drop a `NOT NULL` in place. The standard
  procedure disables foreign keys around the copy, but `PRAGMA foreign_keys` is a no-op inside a
  transaction and this runner applies each migration atomically (0001 documents the pragma trap), while
  `ON DELETE RESTRICT` is immediate and cannot be deferred. So `transcript_segment` — the only dependent
  — is copied to a scratch table, dropped, recreated verbatim after the rebuild, and its rows restored.
- **`name_variant_fts`** is added as an external-content FTS5 table over `variant_name`, with the same
  tokenizer (`unicode61 remove_diacritics 2`) and the same insert/update/delete triggers as `0003`, plus
  a `rebuild` so a database that already holds variants becomes searchable the moment it upgrades.
- **`fts.search_name_variants()` and `SearchResults.name_variants`** expose the index. Kept as its own
  hit kind rather than merged into `PersonHit`: the matched text is a different fact — the person's row
  does not say "López", a variant row does — and a UI that wants to show *why* a person matched needs
  that distinction.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Gap A: keep `NOT NULL`, store `sha256(url bytes)` as an identity anchor | Works on the old schema, but repurposes a content address into a URL fingerprint, must be rewritten when real bytes arrive, and leaves a value in the column that is not what the column says it is. |
| Gap A: keep `NOT NULL`, store an all-zeros placeholder per row | The M0 convention works only for one row (it collides under `UNIQUE`), and a zero hash is a fabricated claim that this object has been hashed. |
| Gap A: add a nullable `content_hash` column and leave `sha256` alone | Two columns for one fact, one of them permanently empty for remote rows, and every reader would have to know which to trust. |
| Gap A: defer media writes to Task 1.7 | Task 1.5's acceptance item ("OBJE `FILE` https URLs become URL-carrying `MediaObject`") would stay unmet, and the 30 objects would be re-derived from the file later instead of imported once. |
| Gap B: SQL-join search over `name_variant` without an index | Slower on every search, and accent folding would have to happen in Python — a second place where "López" and "lopez" are decided to be one word. |
| Gap B: defer the index to the search slice | The variants would be stored and unsearchable meanwhile; the acceptance item would be open for a milestone while looking done. |

## Consequences

- **A remote media row is honestly incomplete.** `sha256 IS NULL` is visible and queryable — "which
  objects have not been fetched yet" is one predicate — where a placeholder hash would have answered
  that question wrongly forever.
- **The migration carries real DDL surgery.** It rebuilds a table and recreates its dependent, so the
  upgrade path is tested with rows in both tables (`test_an_existing_database_upgrades_with_its_media_
  and_segments_intact`) and `PRAGMA foreign_key_check` is asserted clean afterwards. A migration that
  lost a photograph would be worse than the gap it closed.
- **Search now has four surfaces.** `rebuild_search_index()` returns four names, the storage table
  census lists nine more derived tables, and `MIGRATION_COUNT` moves to 6 — each updated in the same
  commit so a quiet omission fails a test instead of a search.
- **A retired person is not found through a live variant row** (and vice versa): liveness is decided by
  both content rows, not by the index, following ADR-005's rule that the index never holds a second
  copy of a fact.
- **Still deferred, and named:** person↔media association has no link table (Task 1.7), and nothing
  yet writes the fetched byte hash into a NULL `sha256` (also Task 1.7).
