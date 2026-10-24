-- 0003: full-text search over the three kinds of text a researcher actually types into a box.
--
-- Why this exists: finding "the Seoane family" must not require knowing which record the name sits
-- in. Person names, source titles and citations, and extracted evidence text are the surfaces where
-- a search is asked; everything else is reached by traversal (Task 0.8) or by id.
--
-- Why EXTERNAL CONTENT: the index stores no copy of the words. Each entry points at a row in
-- `person` / `source` / `evidence`, so the text a hit displays is the live row, and there is no
-- second copy to drift out of step with the record it claims to describe. Rowids are stable across
-- VACUUM (verified against SQLite 3.49 before this was written), which is what external content
-- depends on; `rebuild_search_index()` in `fts.py` remains the documented repair if an index ever
-- has to be thrown away and rebuilt from the records.
--
-- Why TRIGGERS rather than keeping the index in Python: a trigger fires for every write, including
-- ones that bypass the repositories -- a restore, a debugging session, a future MCP tool. An index
-- maintained only by the code path it accelerates is correct until the first time something else
-- writes.
--
-- Why retired rows stay IN the index: tombstoning is an UPDATE, so the trigger re-indexes rather
-- than removes, and "show me that record even though I retired it" stays answerable. Whether a hit
-- is live is decided at query time by joining back to the content row -- one place where liveness is
-- decided, rather than two that can disagree.
--
-- Why `remove_diacritics 2`: this is a Galician and Spanish corpus. Núñez, Nunez, Seoane and Seóane
-- have to be findable by the same keystrokes; folding accents is what makes a search over parish
-- records usable without the researcher guessing which spelling a transcriber happened to use. The
-- fold applies to the index and the query alike, so it never changes stored text -- `person` still
-- holds "Núñez" exactly as written.

CREATE VIRTUAL TABLE person_fts USING fts5(
    normalized_name,
    given_name,
    surname,
    content='person',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

-- Titles and citations together: a shelfmark ("leg. 1234") and the archive's own name are both
-- things a researcher remembers and searches for.
CREATE VIRTUAL TABLE source_fts USING fts5(
    title,
    citation,
    content='source',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

-- The quotations themselves. Searching what was extracted is how a phrase from one baptismal entry
-- turns up in a different record years later.
CREATE VIRTUAL TABLE evidence_fts USING fts5(
    extracted_text,
    content='evidence',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

-- ---------------------------------------------------------------- person index maintenance

CREATE TRIGGER person_fts_after_insert AFTER INSERT ON person BEGIN
    INSERT INTO person_fts (rowid, normalized_name, given_name, surname)
    VALUES (new.rowid, new.normalized_name, new.given_name, new.surname);
END;

CREATE TRIGGER person_fts_after_delete AFTER DELETE ON person BEGIN
    INSERT INTO person_fts (person_fts, rowid, normalized_name, given_name, surname)
    VALUES ('delete', old.rowid, old.normalized_name, old.given_name, old.surname);
END;

CREATE TRIGGER person_fts_after_update AFTER UPDATE ON person BEGIN
    INSERT INTO person_fts (person_fts, rowid, normalized_name, given_name, surname)
    VALUES ('delete', old.rowid, old.normalized_name, old.given_name, old.surname);
    INSERT INTO person_fts (rowid, normalized_name, given_name, surname)
    VALUES (new.rowid, new.normalized_name, new.given_name, new.surname);
END;

-- ---------------------------------------------------------------- source index maintenance

CREATE TRIGGER source_fts_after_insert AFTER INSERT ON source BEGIN
    INSERT INTO source_fts (rowid, title, citation)
    VALUES (new.rowid, new.title, new.citation);
END;

CREATE TRIGGER source_fts_after_delete AFTER DELETE ON source BEGIN
    INSERT INTO source_fts (source_fts, rowid, title, citation)
    VALUES ('delete', old.rowid, old.title, old.citation);
END;

CREATE TRIGGER source_fts_after_update AFTER UPDATE ON source BEGIN
    INSERT INTO source_fts (source_fts, rowid, title, citation)
    VALUES ('delete', old.rowid, old.title, old.citation);
    INSERT INTO source_fts (rowid, title, citation)
    VALUES (new.rowid, new.title, new.citation);
END;

-- ---------------------------------------------------------------- evidence index maintenance

CREATE TRIGGER evidence_fts_after_insert AFTER INSERT ON evidence BEGIN
    INSERT INTO evidence_fts (rowid, extracted_text)
    VALUES (new.rowid, new.extracted_text);
END;

CREATE TRIGGER evidence_fts_after_delete AFTER DELETE ON evidence BEGIN
    INSERT INTO evidence_fts (evidence_fts, rowid, extracted_text)
    VALUES ('delete', old.rowid, old.extracted_text);
END;

CREATE TRIGGER evidence_fts_after_update AFTER UPDATE ON evidence BEGIN
    INSERT INTO evidence_fts (evidence_fts, rowid, extracted_text)
    VALUES ('delete', old.rowid, old.extracted_text);
    INSERT INTO evidence_fts (rowid, extracted_text)
    VALUES (new.rowid, new.extracted_text);
END;

-- A database that already holds records must become searchable the moment this migration runs: an
-- index built only from now on would silently miss everything imported before it. `rebuild` reads
-- the content tables and constructs the index from them, which is also what a fresh (empty) database
-- pays for at essentially zero cost.
INSERT INTO person_fts (person_fts) VALUES ('rebuild');
INSERT INTO source_fts (source_fts) VALUES ('rebuild');
INSERT INTO evidence_fts (evidence_fts) VALUES ('rebuild');
