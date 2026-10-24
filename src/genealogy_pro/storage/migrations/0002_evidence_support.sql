-- 0002_evidence_support.sql — the SUPPORTS edge, explainability components, source lineage.
--
-- Three tables that SPEC §4 and §5 require but 0001 could not express on its own. Each closes a gap
-- where a rule stated in prose had no representation on disk, which is how "the repository rejects
-- it" quietly becomes "nothing rejects it".
--
--   * `(Evidence)-[:SUPPORTS]->(Claim)` (SPEC §4) — without it, "a claim must have evidence" cannot
--     be checked at all, and neither can `source_count` for the PROVEN gate.
--   * Per-component scores (SPEC §5: "every component value is persisted alongside the score") — a
--     bare 97 is not explainable, and SPEC §10 requires evidence panels beside conclusions.
--   * Source lineage — see `source_derivation` below for why independence needs it.
--
-- Modelled on how the field states this, rather than invented here: GEDCOM X separates Evidence from
-- Conclusion with `wasDerivedFrom`, which is the same shape as Source -> Evidence -> Claim; GEDCOM
-- 5.5.1 hangs QUALITY_OF_DATA off the *citation* rather than the source, which is why `quality` sits
-- on the link below and not on `source`.

-- ---------------------------------------------------------------- the SUPPORTS edge
-- A claim's evidence set (SPEC §5 calls it E). Tombstoned rather than deleted: what supported a
-- conclusion in 2027 is part of why it was believed, so removing the link must leave the row.
CREATE TABLE claim_support (
    id             INTEGER PRIMARY KEY,
    claim_id       TEXT NOT NULL REFERENCES claim (id) ON DELETE RESTRICT,
    evidence_id    TEXT NOT NULL REFERENCES evidence (id) ON DELETE RESTRICT,
    -- GEDCOM 5.5.1 QUALITY_OF_DATA on a citation: 0 inappropriate, 1 unstated, 2 secondary-quality
    -- information, 3 primary-quality information. It belongs to the link and not to `source.tier`
    -- because one parish entry is primary information for the baptism date it records and secondhand
    -- for the grandparent it names in passing. NULL means "inherit the source's tier" — the
    -- researcher has asserted nothing, which scoring must be able to tell apart from a judgement of 1.
    quality        INTEGER CHECK (quality IS NULL OR quality BETWEEN 0 AND 3),
    -- Evidence analysis statement: one sentence on why this extract supports this claim. Kept per
    -- link because the same extract can support a birth date and say nothing about a marriage.
    analysis_note  TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    removed_at     TEXT
) STRICT;

-- One live link per pair. A tombstoned link stays, so re-asserting the same support later is a new
-- row rather than an edit of history.
CREATE UNIQUE INDEX ux_claim_support_live
    ON claim_support (claim_id, evidence_id)
    WHERE removed_at IS NULL;

-- Reverse direction: "which conclusions does this extract vouch for?" — what an evidence panel and a
-- retraction both need, and unreachable without it now that the pair index leads with `claim_id`.
CREATE INDEX ix_claim_support_evidence ON claim_support (evidence_id);

-- ---------------------------------------------------------------- score explainability
-- The five components of SPEC §5, one row each, so a UI can show how 97 was reached. Derived data,
-- not provenance: recomputed deterministically from the evidence set, so re-scoring overwrites and
-- the before-state lives in `provenance_log` rather than being duplicated here.
CREATE TABLE claim_score_component (
    claim_id       TEXT NOT NULL REFERENCES claim (id) ON DELETE RESTRICT,
    component      TEXT NOT NULL CHECK (length(trim(component)) > 0),
    value          REAL NOT NULL CHECK (value BETWEEN 0 AND 1),
    -- The weight actually used. Weights are pack-overridable (SPEC §5), so recording only
    -- `policy_version` would not pin them down; with the weight stored, a persisted explanation is
    -- reproducible years later without knowing which region pack was active at the time.
    weight         REAL NOT NULL CHECK (weight BETWEEN 0 AND 100),
    policy_version INTEGER,
    PRIMARY KEY (claim_id, component)
) STRICT;

-- ---------------------------------------------------------------- source lineage
-- Why this exists: independence has to be counted in *original records*, not in websites. An image of
-- a Baptismal register entry from Santiago hosted on MyHeritage and the same page photographed for
-- FamilySearch are two providers and one source. Counting providers would call that corroboration
-- and let a duplicate satisfy `PROVEN` — which is precisely the error the gate exists to prevent, so
-- derivatives must collapse onto their root original before anything is counted.
--
-- A table rather than a column on `source` because derivation is not always one-to-one: an index or
-- a transcribed summary can derive from many originals, and a single column would force either a
-- false choice between them or a serialised list in TEXT.
CREATE TABLE source_derivation (
    id                   INTEGER PRIMARY KEY,
    derivative_source_id TEXT NOT NULL REFERENCES source (id) ON DELETE RESTRICT,
    original_source_id   TEXT NOT NULL REFERENCES source (id) ON DELETE RESTRICT,
    created_at           TEXT NOT NULL,
    removed_at           TEXT,
    -- A record cannot be its own ancestor. Longer cycles are refused by the repository: SQL has no
    -- practical way to reject them here, and an acyclic graph is what makes "root original" defined.
    CHECK (derivative_source_id <> original_source_id)
) STRICT;

CREATE UNIQUE INDEX ux_source_derivation_live
    ON source_derivation (derivative_source_id, original_source_id)
    WHERE removed_at IS NULL;

-- Walking lineage upward from an original: "what copies of this record did we collect?"
CREATE INDEX ix_source_derivation_original ON source_derivation (original_source_id);
