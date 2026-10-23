-- 0001_initial_schema.sql — Genealogy Pro storage baseline (SPEC.md §4, Task 0.6).
--
-- Evidence-first, never lineage-first: Source -> Evidence -> Claim -> Person. There is deliberately
-- no child-of edge anywhere in this schema; parentage is a `claim` with role edges, which is what
-- lets two competing sets of parents coexist for one child (SPEC §4).
--
-- Three rules are enforced *here*, in the database, and not only in Python:
--
--   1. ON DELETE RESTRICT on every foreign key. No cascade path exists, so no single delete can
--      erase provenance. Deleting a provider that still has sources is refused (SPEC §12 "Never").
--   2. NOT NULL plus length(trim(x)) > 0 on the fields whose emptiness would fake an evidence
--      trail: citation, extracted_text, names. A blank citation is not a citable source.
--   3. Numeric ranges — confidence 0..100, coordinates, year ordering, sha256 length. These are
--      sanity bounds, not genealogical judgement.
--
-- What is deliberately NOT checked here: status/band/tier/kind vocabularies. Those live in
-- domain/enums.py as the single source of truth; duplicating them in CHECK constraints would create
-- a second place to maintain and make adding one enum member require a table rebuild. The
-- repository layer (Task 0.7) validates vocabulary on every write.
--
-- Timestamps have no DEFAULT: a missing timestamp is a bug in the caller, and silently stamping
-- "now" would date an event that happened at an unknown time.
--
-- Foreign-key enforcement is a per-connection pragma that SQLite ignores inside a transaction, so it
-- is set by engine.connect() rather than here; this file is pure DDL.

-- Version tracking is deliberately absent here: `schema_migration` cannot record itself, so
-- migrator.ensure_schema_table() creates it before any migration runs. Its shape is frozen --
-- renaming a column would break every database already on disk.

-- ---------------------------------------------------------------- application state
-- policy_version, embedding model + dimension, last import summary: values the app reads back.
CREATE TABLE meta (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
) STRICT;

-- ---------------------------------------------------------------- places
-- Defined before the evidence chain because `claim` and `event` reference them.

CREATE TABLE place (
    id              TEXT PRIMARY KEY,
    label           TEXT NOT NULL CHECK (length(trim(label)) > 0),
    -- Written by the repository from domain.text.fold_accents: SQL cannot fold "Coruña"/"coruna",
    -- and accent-insensitive lookup is what keeps A Coruña findable from either spelling.
    label_folded    TEXT NOT NULL CHECK (length(trim(label_folded)) > 0),
    authority_id    TEXT UNIQUE,
    country         TEXT,
    latitude        REAL CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude       REAL CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    from_year       INTEGER,
    to_year         INTEGER,
    created_at      TEXT NOT NULL,
    updated_at      TEXT,
    tombstoned_at   TEXT,
    CHECK (from_year IS NULL OR to_year IS NULL OR from_year <= to_year)
) STRICT;

-- One row per dated parent assertion, not a JSON blob: containment has to be answerable in SQL for
-- the graph store (Task 0.8), and two rows with different spans are how a boundary change is stored
-- without either one overwriting the other.
--
-- Surrogate integer key on purpose: this is an embedded value, not a domain entity, so it needs no
-- UUIDv7 prefix — but it does need identity, because UNIQUE() would treat two NULL year bounds as
-- distinct and let the same open-ended assertion be recorded twice. The expression index below
-- closes that hole with COALESCE sentinels.
CREATE TABLE jurisdiction_assertion (
    id                  INTEGER PRIMARY KEY,
    place_id            TEXT NOT NULL REFERENCES place (id) ON DELETE RESTRICT,
    parent_label        TEXT NOT NULL CHECK (length(trim(parent_label)) > 0),
    -- Opaque level name ('parish', 'concello', 'gmina'): compared, never interpreted (SPEC §7).
    level               TEXT NOT NULL CHECK (length(trim(level)) > 0),
    parent_authority_id TEXT,
    from_year           INTEGER,
    to_year             INTEGER,
    CHECK (from_year IS NULL OR to_year IS NULL OR from_year <= to_year)
) STRICT;

CREATE UNIQUE INDEX ux_jurisdiction_identity
    ON jurisdiction_assertion (
        place_id,
        level,
        parent_label,
        COALESCE(from_year, -9999),
        COALESCE(to_year, 9999)
    );

-- Unresolved strings are tracked here and never in `place` (SPEC §4). `resolved_place_id` being
-- NULL *is* the open state — no separate status vocabulary to drift out of date.
CREATE TABLE place_candidate (
    id                 TEXT PRIMARY KEY,
    raw                TEXT NOT NULL CHECK (length(trim(raw)) > 0),
    components_json    TEXT NOT NULL DEFAULT '[]',
    reason             TEXT,
    resolved_place_id  TEXT REFERENCES place (id) ON DELETE RESTRICT,
    created_at         TEXT NOT NULL
) STRICT;

CREATE UNIQUE INDEX ux_place_candidate_raw ON place_candidate (raw);

-- ---------------------------------------------------------------- evidence chain
CREATE TABLE person (
    id               TEXT PRIMARY KEY,
    normalized_name  TEXT NOT NULL CHECK (length(trim(normalized_name)) > 0),
    given_name       TEXT,
    surname          TEXT,
    sex              TEXT,
    birth_year       INTEGER CHECK (birth_year IS NULL OR birth_year BETWEEN 1 AND 9999),
    death_year       INTEGER CHECK (death_year IS NULL OR death_year BETWEEN 1 AND 9999),
    -- TriState: 'yes' | 'no' | 'unknown'. Unknown is a state of research, not a no (SPEC §4).
    living           TEXT NOT NULL DEFAULT 'unknown',
    created_at       TEXT NOT NULL,
    updated_at       TEXT,
    tombstoned_at    TEXT
) STRICT;

CREATE TABLE provider (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL CHECK (length(trim(name)) > 0),
    kind           TEXT NOT NULL CHECK (length(trim(kind)) > 0),
    country        TEXT,
    url            TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT,
    tombstoned_at  TEXT
) STRICT;

CREATE TABLE source (
    id                    TEXT PRIMARY KEY,
    provider_id           TEXT NOT NULL REFERENCES provider (id) ON DELETE RESTRICT,
    title                 TEXT NOT NULL CHECK (length(trim(title)) > 0),
    -- The verbatim citation text: what a researcher would paste into a footnote.
    citation              TEXT NOT NULL CHECK (length(trim(citation)) > 0),
    retrieved_at          TEXT NOT NULL,
    tier                  INTEGER NOT NULL,
    source_type           TEXT,
    repository_reference  TEXT,
    image_path            TEXT,
    -- User-saved third-party record URL: provenance for a page someone else hosts (Task 1.7).
    url                   TEXT,
    language              TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT,
    tombstoned_at         TEXT
) STRICT;

CREATE TABLE evidence (
    id                     TEXT PRIMARY KEY,
    source_id              TEXT NOT NULL REFERENCES source (id) ON DELETE RESTRICT,
    evidence_type          TEXT NOT NULL CHECK (length(trim(evidence_type)) > 0),
    -- Quotation from the record, never a paraphrase of what the researcher believes.
    extracted_text         TEXT NOT NULL CHECK (length(trim(extracted_text)) > 0),
    created_at             TEXT NOT NULL,
    confidence             INTEGER CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 100),
    -- Ordered transcript segment ids; codec lives with the repositories (Task 0.7).
    segment_ids_json       TEXT NOT NULL DEFAULT '[]',
    tombstoned_at          TEXT
) STRICT;

CREATE TABLE claim (
    id                 TEXT PRIMARY KEY,
    claim_type         TEXT NOT NULL CHECK (length(trim(claim_type)) > 0),
    subject_person_id  TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    status             TEXT NOT NULL DEFAULT 'HYPOTHESIS',
    value              TEXT,
    -- Raw genealogical string ("ABT 1884", "BET 1850 AND 1852"); parsing stays in normalization.
    event_date         TEXT,
    place_id           TEXT REFERENCES place (id) ON DELETE RESTRICT,
    score              INTEGER CHECK (score IS NULL OR score BETWEEN 0 AND 100),
    band               TEXT,
    -- Which policy version produced `score`: conclusions must survive a later threshold change.
    policy_version     INTEGER,
    created_at         TEXT NOT NULL,
    updated_at         TEXT,
    tombstoned_at      TEXT
) STRICT;

-- Role edges replace lineage edges: one child row plus one parent row per candidate parent, across
-- as many competing claims as the evidence supports.
CREATE TABLE claim_role (
    claim_id   TEXT NOT NULL REFERENCES claim (id) ON DELETE RESTRICT,
    person_id  TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    role       TEXT NOT NULL CHECK (length(trim(role)) > 0),
    PRIMARY KEY (claim_id, person_id, role)
) STRICT;

CREATE TABLE event (
    id             TEXT PRIMARY KEY,
    type           TEXT NOT NULL CHECK (length(trim(type)) > 0),
    date           TEXT,
    place_id       TEXT REFERENCES place (id) ON DELETE RESTRICT,
    description    TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT,
    tombstoned_at  TEXT
) STRICT;

-- Same role-edge pattern as claim_role, so a marriage keeps two spouses and a baptism keeps its
-- witnesses and godparents without any direct person-to-person edge (FAN analysis, M5).
CREATE TABLE event_participant (
    event_id   TEXT NOT NULL REFERENCES event (id) ON DELETE RESTRICT,
    person_id  TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    role       TEXT NOT NULL CHECK (length(trim(role)) > 0),
    PRIMARY KEY (event_id, person_id, role)
) STRICT;

-- ---------------------------------------------------------------- supporting records
CREATE TABLE name_variant (
    id             TEXT PRIMARY KEY,
    person_id      TEXT NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    variant_name   TEXT NOT NULL CHECK (length(trim(variant_name)) > 0),
    kind           TEXT,
    source_id      TEXT REFERENCES source (id) ON DELETE RESTRICT,
    created_at     TEXT NOT NULL,
    tombstoned_at  TEXT
) STRICT;

CREATE TABLE associate (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL CHECK (length(trim(name)) > 0),
    role           TEXT NOT NULL CHECK (length(trim(role)) > 0),
    created_at     TEXT NOT NULL,
    updated_at     TEXT,
    tombstoned_at  TEXT
) STRICT;

CREATE TABLE hypothesis (
    id             TEXT PRIMARY KEY,
    statement      TEXT NOT NULL CHECK (length(trim(statement)) > 0),
    status         TEXT NOT NULL DEFAULT 'active',
    created_at     TEXT NOT NULL,
    updated_at     TEXT,
    tombstoned_at  TEXT
) STRICT;

CREATE TABLE contradiction (
    id             TEXT PRIMARY KEY,
    subject_kind   TEXT NOT NULL CHECK (length(trim(subject_kind)) > 0),
    subject_id     TEXT NOT NULL CHECK (length(trim(subject_id)) > 0),
    field_name     TEXT NOT NULL CHECK (length(trim(field_name)) > 0),
    explanation    TEXT NOT NULL CHECK (length(trim(explanation)) > 0),
    resolved_at    TEXT,
    created_at     TEXT NOT NULL,
    tombstoned_at  TEXT
) STRICT;

CREATE TABLE media_object (
    id             TEXT PRIMARY KEY,
    path           TEXT,
    url            TEXT,
    mime_type      TEXT NOT NULL CHECK (length(trim(mime_type)) > 0),
    -- Content address: one image imported twice is still one object.
    sha256         TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64),
    captured_at    TEXT,
    created_at     TEXT NOT NULL,
    tombstoned_at  TEXT,
    -- A media row that points at neither a file nor a URL describes nothing.
    CHECK (path IS NOT NULL OR url IS NOT NULL)
) STRICT;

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

CREATE TABLE research_question (
    id          TEXT PRIMARY KEY,
    question    TEXT NOT NULL CHECK (length(trim(question)) > 0),
    created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE research_task (
    id           TEXT PRIMARY KEY,
    description  TEXT NOT NULL CHECK (length(trim(description)) > 0),
    priority     INTEGER NOT NULL DEFAULT 50,
    status       TEXT NOT NULL DEFAULT 'open',
    created_at   TEXT NOT NULL,
    updated_at   TEXT
) STRICT;

-- ---------------------------------------------------------------- import identity and jobs
-- Producer-side ids (MyHeritage writes `_UID` on nearly every record). Scoped per provider because
-- two producers may mint the same string. Re-import updates in place instead of duplicating people.
CREATE TABLE external_ref (
    provider_id  TEXT NOT NULL REFERENCES provider (id) ON DELETE RESTRICT,
    tag          TEXT NOT NULL CHECK (length(trim(tag)) > 0),
    value        TEXT NOT NULL CHECK (length(trim(value)) > 0),
    entity_id    TEXT NOT NULL CHECK (length(trim(entity_id)) > 0),
    PRIMARY KEY (provider_id, tag, value)
) STRICT;

-- Infrastructure work (transcription, extraction, import), not a genealogical object: plain UUIDv7,
-- no domain id prefix. Cancellable and resumable, hence progress + attempts + finished_at.
CREATE TABLE jobs (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (length(trim(kind)) > 0),
    status        TEXT NOT NULL DEFAULT 'queued',
    payload_json  TEXT NOT NULL DEFAULT '{}',
    result_json   TEXT,
    error         TEXT,
    progress      REAL CHECK (progress IS NULL OR progress BETWEEN 0 AND 1),
    attempts      INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    created_at    TEXT NOT NULL,
    updated_at    TEXT,
    finished_at   TEXT
) STRICT;

-- ---------------------------------------------------------------- audit trail
-- Append-only. `seq` is the total order; `prev_link` carries the previous entry's hash so editing
-- or removing one entry breaks every link after it (chain built by Task 0.7).
--
-- The payloads sit next to their hashes on purpose: a hash proves something changed, the JSON says
-- what — which is what "what did this record say last Tuesday?" needs, and what restore-identity
-- checks in Task 0.9 compare against.
CREATE TABLE provenance_log (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    id           TEXT NOT NULL UNIQUE,
    at           TEXT NOT NULL,
    actor_kind   TEXT NOT NULL CHECK (length(trim(actor_kind)) > 0),
    action       TEXT NOT NULL CHECK (length(trim(action)) > 0),
    entity_id    TEXT NOT NULL CHECK (length(trim(entity_id)) > 0),
    reason       TEXT NOT NULL DEFAULT '',
    before_hash  TEXT,
    after_hash   TEXT,
    before_json  TEXT,
    after_json   TEXT,
    prev_link    TEXT NOT NULL
) STRICT;

-- The log is the one table where UPDATE and DELETE are refused outright rather than tombstoned:
-- "nothing is ever truly deleted" only means something if history cannot be rewritten.
CREATE TRIGGER provenance_log_no_update
BEFORE UPDATE ON provenance_log
BEGIN
    SELECT RAISE(ABORT, 'provenance_log is append-only: a correction is an appended entry');
END;

CREATE TRIGGER provenance_log_no_delete
BEFORE DELETE ON provenance_log
BEGIN
    SELECT RAISE(ABORT, 'provenance_log entries are never deleted (SPEC §12 "Never")');
END;

-- ---------------------------------------------------------------- traversal indexes
-- Every index below exists for a named query in SPEC §13, not for generality.
CREATE INDEX ix_provenance_entity ON provenance_log (entity_id);
CREATE INDEX ix_provenance_at ON provenance_log (at);
CREATE INDEX ix_person_name ON person (normalized_name);
CREATE INDEX ix_person_birth_year ON person (birth_year);
CREATE INDEX ix_source_provider ON source (provider_id);
CREATE INDEX ix_evidence_source ON evidence (source_id);
CREATE INDEX ix_claim_subject ON claim (subject_person_id);
CREATE INDEX ix_claim_place ON claim (place_id);
-- Descendant walks start at a person; without this the recursive CTE scans every role edge.
CREATE INDEX ix_claim_role_person ON claim_role (person_id);
CREATE INDEX ix_event_participant_person ON event_participant (person_id);
CREATE INDEX ix_name_variant_person ON name_variant (person_id);
CREATE INDEX ix_place_label_folded ON place (label_folded);
CREATE INDEX ix_jurisdiction_place ON jurisdiction_assertion (place_id, level);
CREATE INDEX ix_external_ref_entity ON external_ref (entity_id);
CREATE INDEX ix_jobs_status ON jobs (status);
