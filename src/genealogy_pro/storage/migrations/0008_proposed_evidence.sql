-- 0008_proposed_evidence.sql — the holding pen a model's output must pass through (Task 1.12).
-- SPEC §6 rule 1: "AI output lands in proposed_evidence, never directly in conclusions." This
-- is the only table a model may write to, and leaving it requires a human decision. See
-- docs/adrs/ADR-016-review-queue-as-a-one-way-door.md. Approved as a schema change under
-- SPEC §12 by the project owner on 2026-10-31 before the migration was written.
--
-- Why a table instead of a HYPOTHESIS claim: a claim is already a conclusion, and putting a
-- guess there would make the queue a filter that had to be applied *after* the fact. Pending
-- material has to sit somewhere the scoring engine and every read path provably ignore.
CREATE TABLE proposed_evidence (
    id                 TEXT PRIMARY KEY,
    -- The citation the model was shown. A proposal with no source could never become evidence,
    -- so it cannot be written at all.
    source_id          TEXT NOT NULL REFERENCES source (id) ON DELETE RESTRICT,
    -- The page the transcript came from, when there was one.
    media_id           TEXT REFERENCES media_object (id) ON DELETE RESTRICT,
    -- Transcript segments the quoted text came from, as a JSON array of ids.
    transcript_segment_ids TEXT NOT NULL DEFAULT '[]',
    -- Which page of the record the model was shown, when a page was identified. A reviewer
    -- judging a transcription needs to know where to look.
    page_number INTEGER,
    claim_type         TEXT NOT NULL CHECK (length(trim(claim_type)) > 0),
    subject_person_id TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    value              TEXT,
    event_date         TEXT,
    -- The words the model pointed at. Empty here would mean a proposal with nothing to review.
    extracted_text     TEXT NOT NULL CHECK (length(trim(extracted_text)) > 0),
    -- Model/segment confidence, NULL when the text was never transcribed and no band exists.
    confidence         INTEGER CHECK (confidence IS NULL OR (confidence BETWEEN 0 AND 100)),
    model_id           TEXT NOT NULL CHECK (length(trim(model_id)) > 0),
    prompt_hash        TEXT NOT NULL CHECK (length(prompt_hash) = 64),
    status             TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'rejected')),
    decided_at         TEXT,
    decision_note      TEXT,
    -- The conclusion an acceptance created. NULL until somebody decides.
    result_claim_id    TEXT REFERENCES claim (id) ON DELETE RESTRICT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT,
    tombstoned_at      TEXT,
    -- A decision is recorded with a timestamp, and an acceptance is recorded with the claim it
    -- produced: "accepted" without an outcome is exactly the state this table exists to prevent.
    CHECK ((status = 'pending') = (decided_at IS NULL)),
    CHECK ((status = 'accepted') = (result_claim_id IS NOT NULL))
) STRICT;

CREATE INDEX idx_proposed_evidence_pending
    ON proposed_evidence (status, created_at);

CREATE INDEX idx_proposed_evidence_person
    ON proposed_evidence (subject_person_id, status);
