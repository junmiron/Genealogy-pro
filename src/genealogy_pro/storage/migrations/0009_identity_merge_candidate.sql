-- 0009_identity_merge_candidate.sql — human-reviewed identity suggestions (M3).
-- M3 keeps an identity suggestion separate from claims and from people. A score proposes a pair;
-- a person records the decision. No row here is a person merge or an automatic identity change.
CREATE TABLE identity_merge_candidate (
    id                  TEXT PRIMARY KEY,
    person_a_id         TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    person_b_id         TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    provider_id         TEXT NOT NULL CHECK (length(trim(provider_id)) > 0),
    source_reference    TEXT NOT NULL CHECK (length(trim(source_reference)) > 0),
    score               INTEGER NOT NULL CHECK (score BETWEEN 70 AND 100),
    signals_json        TEXT NOT NULL CHECK (json_valid(signals_json)),
    reason              TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    status              TEXT NOT NULL DEFAULT 'pending',
    created_at          TEXT NOT NULL,
    decided_at          TEXT,
    decision_note       TEXT,
    CHECK (person_a_id <> person_b_id),
    CHECK ((status = 'pending') = (decided_at IS NULL)),
    CHECK ((status = 'pending') = (decision_note IS NULL))
) STRICT;

CREATE INDEX idx_identity_merge_candidate_queue
    ON identity_merge_candidate (status, created_at, id);

CREATE INDEX idx_identity_merge_candidate_people
    ON identity_merge_candidate (person_a_id, person_b_id, status);
