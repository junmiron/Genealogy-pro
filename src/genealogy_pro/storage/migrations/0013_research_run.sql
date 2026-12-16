-- 0013_research_run.sql - a repeatable queue of searches, its items and its log (M6).
-- A run is one working session over chosen people; an item is one search (source, spellings, year
-- window); the log keeps every outcome so a finished search is not queued again unless asked.
-- Nothing here accepts a result: pasted text goes through intake and only pending proposals come
-- out of it, so the queue can never turn a machine read into a conclusion.
CREATE TABLE research_run (
    id          TEXT PRIMARY KEY,
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE research_run_item (
    id              TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES research_run (id) ON DELETE RESTRICT,
    search_key      TEXT NOT NULL,
    source_id       TEXT NOT NULL,
    surnames_json   TEXT NOT NULL CHECK (json_valid(surnames_json)),
    year_from       INTEGER,
    year_to         INTEGER,
    person_ids_json TEXT NOT NULL CHECK (json_valid(person_ids_json)),
    state           TEXT NOT NULL DEFAULT 'pending'
                    CHECK (state IN ('pending', 'needs_confirmation', 'waiting_user', 'found',
                                     'nothing_found', 'failed', 'skipped')),
    state_reason    TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (run_id, search_key),
    CHECK (year_from IS NULL OR year_to IS NULL OR year_from <= year_to)
) STRICT;

CREATE INDEX idx_research_run_item_queue
    ON research_run_item (run_id, state, created_at, id);

CREATE INDEX idx_research_run_item_key
    ON research_run_item (search_key);

CREATE TABLE research_run_log (
    id          TEXT PRIMARY KEY,
    search_key  TEXT NOT NULL,
    source_id   TEXT NOT NULL,
    terms       TEXT NOT NULL,
    outcome     TEXT NOT NULL
                CHECK (outcome IN ('found', 'nothing_found', 'failed', 'skipped')),
    note        TEXT NOT NULL DEFAULT '',
    searched_at TEXT NOT NULL
) STRICT;

CREATE INDEX idx_research_run_log_key
    ON research_run_log (search_key, searched_at);
