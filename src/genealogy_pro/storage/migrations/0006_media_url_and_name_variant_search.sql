-- 0006_media_url_and_name_variant_search.sql — two schema gaps that block the GEDCOM import.
--
-- Both were found while planning Task 1.5 (docs/gedcom-domain-mapping.md §7) and put to the user,
-- because SPEC §12 makes any schema change ask-first. Both were approved as recommended, and they
-- ship as one file so the import lands in one gated step rather than two schema revisions.
--
-- Gap A — `media_object.sha256` was NOT NULL UNIQUE.
--   The column is documented as a content address (`CHECK (length(sha256) = 64)`), and a remote
--   object has no bytes to hash. The observed MyHeritage export carries 30 OBJE records that are
--   https URLs and nothing else, so the schema as written could hold at most one of them: the second
--   URL-only row collides on UNIQUE, and an all-zeros placeholder (the M0 test convention) is a
--   fabricated hash in a column that claims to identify content.
--
--   `sha256` therefore becomes nullable: NULL means "no local bytes yet", which is the same
--   convention the rest of the schema uses for "nobody stated it". Identity for a remote row comes
--   from `external_ref(_UID)` plus the URL, and Task 1.7 writes the real byte hash in place when the
--   content is fetched. The CHECK still guards any hash that does exist, so a truncated one cannot
--   slip in. UNIQUE still holds: SQLite treats NULLs as distinct, which is exactly right — two
--   unfetched URLs are not the same object.
--
--   Why the table is rebuilt rather than altered: SQLite cannot drop a NOT NULL constraint in place.
--   The standard procedure turns foreign keys off around the copy, but `PRAGMA foreign_keys` is a
--   no-op inside a transaction (see 0001) and this runner applies every migration in one. The
--   dependent table is therefore saved to a scratch table, dropped, and recreated after the rebuild
--   — `ON DELETE RESTRICT` is immediate and cannot be deferred, so the child has to be out of the
--   way while its parent is replaced. Rows are copied verbatim, so nothing is reinterpreted.
--
-- Gap B — married names were not searchable.
--   `_MARNM` (9 individuals in the observed export) lands in `name_variant`, which is outside every
--   FTS table: `person_fts` indexes only the person row's own name columns. SPEC §4 requires the
--   alternate surname to stay searchable in both forms, because a Galician woman is indexed under
--   her paternal *and* married surname in different records. A second external-content index, built
--   and maintained exactly like `person_fts` in 0003, closes that. Same tokenizer, so `lopez` finds
--   `López` from either table and the researcher never has to guess the spelling.

-- ---------------------------------------------------------------- Gap A: rebuild media_object

-- Scratch copy of the only table that references media_object. A plain temp table: it is a carrier
-- for rows during this transaction, not schema, and it disappears with the connection.
CREATE TEMP TABLE transcript_segment_scratch AS SELECT * FROM transcript_segment;

DROP TABLE transcript_segment;

CREATE TABLE media_object_rebuilt (
    id             TEXT PRIMARY KEY,
    path           TEXT,
    url            TEXT,
    mime_type      TEXT NOT NULL CHECK (length(trim(mime_type)) > 0),
    -- Content address when local bytes exist; NULL = "remote object, nothing fetched yet".
    sha256         TEXT UNIQUE CHECK (sha256 IS NULL OR length(sha256) = 64),
    captured_at    TEXT,
    created_at     TEXT NOT NULL,
    tombstoned_at  TEXT,
    -- A media row that points at neither a file nor a URL describes nothing.
    CHECK (path IS NOT NULL OR url IS NOT NULL)
) STRICT;

INSERT INTO media_object_rebuilt
    (id, path, url, mime_type, sha256, captured_at, created_at, tombstoned_at)
SELECT id, path, url, mime_type, sha256, captured_at, created_at, tombstoned_at
  FROM media_object;

DROP TABLE media_object;

ALTER TABLE media_object_rebuilt RENAME TO media_object;

-- Restored exactly as 0001 declared it, so no constraint or default drifts in the rebuild.
CREATE TABLE transcript_segment (
    id            TEXT PRIMARY KEY,
    media_id      TEXT NOT NULL REFERENCES media_object (id) ON DELETE RESTRICT,
    text          TEXT NOT NULL CHECK (length(trim(text)) > 0),
    -- Per segment, never one blended number per page: a legible line must not vouch for a scrawl.
    confidence    INTEGER NOT NULL CHECK (confidence BETWEEN 0 AND 100),
    model_id      TEXT,
    prompt_hash   TEXT,
    created_at    TEXT NOT NULL
) STRICT;

INSERT INTO transcript_segment
    (id, media_id, text, confidence, model_id, prompt_hash, created_at)
SELECT id, media_id, text, confidence, model_id, prompt_hash, created_at
  FROM transcript_segment_scratch;

DROP TABLE transcript_segment_scratch;

-- ---------------------------------------------------------------- Gap B: name variants indexed

CREATE VIRTUAL TABLE name_variant_fts USING fts5(
    variant_name,
    content='name_variant',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER name_variant_fts_after_insert AFTER INSERT ON name_variant BEGIN
    INSERT INTO name_variant_fts (rowid, variant_name)
    VALUES (new.rowid, new.variant_name);
END;

CREATE TRIGGER name_variant_fts_after_delete AFTER DELETE ON name_variant BEGIN
    INSERT INTO name_variant_fts (name_variant_fts, rowid, variant_name)
    VALUES ('delete', old.rowid, old.variant_name);
END;

CREATE TRIGGER name_variant_fts_after_update AFTER UPDATE ON name_variant BEGIN
    INSERT INTO name_variant_fts (name_variant_fts, rowid, variant_name)
    VALUES ('delete', old.rowid, old.variant_name);
    INSERT INTO name_variant_fts (rowid, variant_name)
    VALUES (new.rowid, new.variant_name);
END;

-- A database that already holds married names must become searchable the moment this runs: an index
-- built only from now on would silently miss every variant imported before it.
INSERT INTO name_variant_fts (name_variant_fts) VALUES ('rebuild');
