-- 0005_contradiction_severity.sql — make contradictions decide anything.
--
-- SPEC §5 spends 15 of 100 points on `consistency` and blocks `PROVEN` on
-- `unresolved_major_conflicts = 0`. Neither was reachable: the table below is the only place a
-- contradiction could live, and it could not express which of SPEC §5's four states a claim was in.
-- So every claim scored "no conflicting evidence" (1.0), collected those 15 points for free, and the
-- gate condition passed by counting an empty table. A conclusion could be `PROVEN` with an unresolved
-- contradiction on it -- v3's defect class, in the one place SPEC §4 says conflicting evidence must
-- stay possible ("Allowed by design") and SPEC §12 forbids destroying.
--
-- Three gaps, three additions. Each is a *distinction* SPEC names that had no representation, which is
-- how "the repository rejects it" quietly becomes "nothing rejects it".
--
--   1. severity            major scores consistency 0.0 and blocks PROVEN; minor scores 0.4 and does
--                          not. Without a column the two collapse into one state, so either every
--                          conflict blocks proof (what storage did until now, stricter than SPEC) or
--                          none does.
--   2. contradiction_side  §4: "Both sides persist." A prose `explanation` cannot be compared, ranked,
--                          re-scored, or attributed to a winner -- it can only be read.
--   3. resolution_outcome  §5 distinguishes "resolved in this claim's favour" (0.7) from an unresolved
--                          conflict (0.4/0.0). `resolved_at` alone cannot tell those apart from a
--                          conflict somebody quietly gave up on, and "we stopped looking" is not a
--                          finding.
--
-- The cross-column rules below are CHECK constraints rather than repository code on purpose: they hold
-- for rows written by a hand-edited file or a restored archive as well as through the API, and an
-- invariant that only holds when callers behave is a convention.

-- ---------------------------------------------------------------- severity
-- DEFAULT 'major' fails closed: if a row ever appears without a stated severity it blocks proof rather
-- than passing for harmless. Safe to introduce because this table holds zero rows today -- nothing has
-- ever written a contradiction -- so no existing conclusion is regraded.
ALTER TABLE contradiction ADD COLUMN severity TEXT NOT NULL DEFAULT 'major'
    CHECK (severity IN ('major', 'minor'));

-- ---------------------------------------------------------------- how it was closed
-- Two values only, and `NULL` means still open: an outcome vocabulary with a "dropped it" member would
-- invite closing conflicts by declaring them settled.
ALTER TABLE contradiction ADD COLUMN resolution_outcome TEXT
    CHECK (
        resolution_outcome IS NULL
        OR resolution_outcome IN ('resolved_in_favour', 'reconciled')
    )
    -- Outcome and timestamp travel together. An adjudication nobody dates cannot be cited, and a
    -- timestamp with no outcome is exactly the ambiguity that would force scoring to guess between 0.7
    -- and 1.0 -- the difference between "researched" and "abandoned", worth 4 points of 100.
    CHECK ((resolution_outcome IS NULL) = (resolved_at IS NULL));

-- Which side won, by number rather than by restating its text, so the winning assertion lives in one
-- place. Three rules, all unrepresentable-rather-than-discouraged:
--   * only sides 1 and 2 exist;
--   * `resolved_in_favour` must name the winner, or "in favour" means nothing;
--   * `reconciled` forbids one, because naming a winner contradicts the outcome that says both stand.
ALTER TABLE contradiction ADD COLUMN preferred_side INTEGER
    CHECK (preferred_side IS NULL OR preferred_side IN (1, 2))
    CHECK (
        resolution_outcome IS NULL
        OR resolution_outcome <> 'resolved_in_favour'
        OR preferred_side IS NOT NULL
    )
    CHECK (
        resolution_outcome IS NULL
        OR resolution_outcome <> 'reconciled'
        OR preferred_side IS NULL
    );

-- ---------------------------------------------------------------- the two alternatives
-- One row per side, keyed by number so `preferred_side` has something to point at. A side may name the
-- extract that asserts it, the claim that asserts it, both, or neither; a side naming neither is still
-- worth keeping -- an oral tradition contradicts a parish entry just as well -- but scoring cannot
-- credit such a resolution to any particular claim, so it treats it as resolved-not-in-favour rather
-- than crediting every claim the contradiction happens to touch.
CREATE TABLE contradiction_side (
    contradiction_id TEXT NOT NULL REFERENCES contradiction (id) ON DELETE RESTRICT,
    side             INTEGER NOT NULL CHECK (side IN (1, 2)),
    -- What was asserted, as written in the record. Deliberately text and not a typed value: comparison
    -- happens once, in Python, against parsed dates and resolved places (evidence/contradictions.py),
    -- while this row's job is to preserve the alternative for a reader years later. A structured column
    -- here would be a second parse that could disagree with the first.
    assertion        TEXT NOT NULL CHECK (length(trim(assertion)) > 0),
    evidence_id      TEXT REFERENCES evidence (id) ON DELETE RESTRICT,
    claim_id         TEXT REFERENCES claim (id) ON DELETE RESTRICT,
    PRIMARY KEY (contradiction_id, side)
) STRICT;

-- "Which conclusions does this extract contradict?" -- what an evidence panel and a retraction both ask,
-- and the direction the primary key above cannot serve.
CREATE INDEX ix_contradiction_side_evidence ON contradiction_side (evidence_id);
CREATE INDEX ix_contradiction_side_claim ON contradiction_side (claim_id);
