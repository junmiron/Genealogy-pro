-- 0011_bulk_document_intake_proposals.sql - batch import manifest + proposal metadata (v1).
-- Additive: extends proposed_evidence for ambiguity grouping; adds batch import manifest tables.
-- No new person/relationship creation path is introduced.

CREATE TABLE IF NOT EXISTS bulk_import_run (
    id            TEXT PRIMARY KEY,
    mode          TEXT NOT NULL CHECK (mode IN ('selected_person', 'match_existing')),
    subject_person_id TEXT REFERENCES person (id) ON DELETE RESTRICT,
    folder_path   TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed', 'cancelled')),
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    summary_json  TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    updated_at    TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS bulk_import_item (
    id             TEXT PRIMARY KEY,
    run_id         TEXT NOT NULL REFERENCES bulk_import_run (id) ON DELETE RESTRICT,
    file_path      TEXT NOT NULL,
    file_hash      TEXT,
    media_id       TEXT REFERENCES media_object (id) ON DELETE RESTRICT,
    status         TEXT NOT NULL CHECK (status IN ('discovered', 'stored', 'transcribed', 'proposed', 'unmatched', 'skipped_duplicate', 'failed')),
    match_status   TEXT CHECK (match_status IS NULL OR match_status IN ('confident', 'uncertain', 'unmatched', 'skipped_duplicate')),
    detail         TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT,
    UNIQUE (run_id, file_path)
) STRICT;

ALTER TABLE proposed_evidence ADD COLUMN batch_run_id TEXT;
ALTER TABLE proposed_evidence ADD COLUMN match_group_id TEXT;
ALTER TABLE proposed_evidence ADD COLUMN match_status TEXT CHECK (match_status IS NULL OR match_status IN ('confident', 'uncertain', 'unmatched'));
ALTER TABLE proposed_evidence ADD COLUMN match_reason TEXT;

CREATE INDEX IF NOT EXISTS idx_proposed_evidence_match_group
    ON proposed_evidence (match_group_id, status);
CREATE INDEX IF NOT EXISTS idx_proposed_evidence_batch_run
    ON proposed_evidence (batch_run_id);
CREATE INDEX IF NOT EXISTS idx_bulk_import_item_run
    ON bulk_import_item (run_id, status);
CREATE INDEX IF NOT EXISTS idx_bulk_import_item_hash
    ON bulk_import_item (file_hash);
