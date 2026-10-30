-- 0007_media_association.sql — a photograph learns whose it is (Task 1.7, ADR-015).
--
-- The observed MyHeritage export carries 30 inline OBJE blocks under INDI records: the file
-- itself says which person each photo belongs to, and there was nowhere to put that. The rows
-- arrived pointing at nothing — a media library without owners is a pile of files, not evidence.
-- This table is the association the mapping doc deferred (§0) until a guarded home existed.
-- The schema change was put to the user on 2026-10-30 (SPEC §12 ask-first) and approved as part
-- of Task 1.7.
--
-- Exactly one owner per link, enforced three ways: this CHECK, a matching rule in
-- `domain/entities.py` (MediaLink.__post_init__), and the repository's `_require` guards.
-- Two owners would read as one ambiguous row; none would re-create the pile.
--
-- `role` stays free TEXT, exactly like `claim_role.role` (0001): "depicts", "commemorates" and
-- whatever Galicia's record vocabulary adds later belong to the caller and to packs (SPEC §7),
-- not to a CHECK that would make every new word a migration.
--
-- Uniqueness needs the COALESCE-sentinel pattern from `jurisdiction_assertion` (0001): plain
-- UNIQUE treats NULL owners as distinct, so it could not stop two live "depicts" rows for one
-- pair. Adding the tombstone timestamp to the key keeps the retirement contract: retiring a
-- link and re-linking later is research, and must not collide with its own history.

CREATE TABLE media_link (
    id             TEXT PRIMARY KEY,
    media_id       TEXT NOT NULL REFERENCES media_object (id) ON DELETE RESTRICT,
    person_id      TEXT REFERENCES person (id) ON DELETE RESTRICT,
    claim_id       TEXT REFERENCES claim (id) ON DELETE RESTRICT,
    role           TEXT NOT NULL CHECK (length(trim(role)) > 0),
    created_at     TEXT NOT NULL,
    tombstoned_at  TEXT,
    -- Exactly one owner: a link must say whose photograph it is, once.
    CHECK ((person_id IS NULL) <> (claim_id IS NULL))
) STRICT;

-- One live link per (media, owner, role), case-insensitive on the role; retired rows stay as
-- history and never block a later re-link.
CREATE UNIQUE INDEX ux_media_link_owner ON media_link (
    media_id,
    COALESCE(person_id, ''),
    COALESCE(claim_id, ''),
    lower(role),
    COALESCE(tombstoned_at, '')
);

CREATE INDEX ix_media_link_person ON media_link (person_id);
CREATE INDEX ix_media_link_claim ON media_link (claim_id);
