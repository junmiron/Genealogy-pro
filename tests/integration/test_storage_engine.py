"""Storage engine, schema and `gpro db init` against real SQLite files (Task 0.6).

These tests use raw SQL rather than repositories on purpose: those arrive in Task 0.7, and the
point here is to prove that **the database itself** refuses what the specification forbids. A caller
that bypasses the repository layer — a hand-run query, a debugging session, a future MCP tool — must
still be unable to write an orphan or blank out a citation.

Expectations are declared *here* rather than imported from the implementation: a test that reads its
own expectation from the code under test cannot notice a table quietly disappearing.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_OK, main
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import (
    EngineError,
    busy_timeout_ms,
    configure,
    connect,
    foreign_key_check,
    foreign_keys_enabled,
    journal_mode,
    record_table_names,
    search_index_table_names,
    snapshot,
    synchronous_level,
    table_names,
)
from genealogy_pro.storage.migrator import default_migrations, init_database

#: Every timestamp in the suite is fixed: a stored timestamp must be exactly what was written.
STAMP = "2026-10-24T09:00:00+00:00"

#: Research data. Adding or renaming one of these means editing this list in the same commit that
#: edits SPEC §4, so an omission fails here instead of at first use.
RECORD_TABLES: frozenset[str] = frozenset(
    {
        # evidence chain — Source -> Evidence -> Claim -> Person (SPEC §4)
        "person",
        "provider",
        "source",
        "evidence",
        "claim",
        "claim_role",
        "claim_support",
        "claim_score_component",
        # copies and transcriptions collapse onto the record they came from
        "source_derivation",
        "event",
        "event_participant",
        # places: resolved records, dated jurisdiction links, unresolved strings kept apart
        "place",
        "jurisdiction_assertion",
        "place_candidate",
        # supporting records named by SPEC §4
        "name_variant",
        "associate",
        "hypothesis",
        "contradiction",
        # a machine suggestion waiting for a human (Task 1.12, SPEC §6 rule 1)
        "proposed_evidence",
        # bulk document intake manifest (v1)
        "bulk_import_run",
        "bulk_import_item",
        # an identity suggestion awaiting a human; never a Person merge (M3, SPEC §5)
        "identity_merge_candidate",
        # both alternatives of a disagreement, kept as data so they can be re-scored (SPEC §4)
        "contradiction_side",
        "media_object",
        # a media object knows whose it is: exactly one person or claim per link (ADR-015)
        "media_link",
        "transcript_segment",
        "research_question",
        "research_task",
        # the research queue and the log of every search (M6)
        "research_run",
        "research_run_item",
        "research_run_log",
        # infrastructure: idempotent import, cancellable work, app state, audit trail, migrations
        "external_ref",
        "jobs",
        "meta",
        "provenance_log",
        "schema_migration",
    }
)

#: Derived search indexes from migrations 0003 and 0006: four FTS5 tables and the shadow tables
#: SQLite builds behind each. Spelled out rather than pattern-matched, so a fifth indexed entity --
#: or an index that quietly failed to build -- fails here. They hold no research data of their own:
#: `backup.py` leaves them out and rebuilds them from the records.
SEARCH_INDEX_TABLES: frozenset[str] = frozenset(
    {
        "person_fts",
        "person_fts_config",
        "person_fts_data",
        "person_fts_docsize",
        "person_fts_idx",
        "name_variant_fts",
        "name_variant_fts_config",
        "name_variant_fts_data",
        "name_variant_fts_docsize",
        "name_variant_fts_idx",
        "source_fts",
        "source_fts_config",
        "source_fts_data",
        "source_fts_docsize",
        "source_fts_idx",
        "evidence_fts",
        "evidence_fts_config",
        "evidence_fts_data",
        "evidence_fts_docsize",
        "evidence_fts_idx",
    }
)

#: Everything `gpro db init` is expected to leave behind.
EXPECTED_TABLES: frozenset[str] = RECORD_TABLES | SEARCH_INDEX_TABLES

#: Migrations applied by `init_database`, counted from the migrator rather than typed by hand. A
#: literal here goes stale the day a migration lands, and a stale count reads as a snapshot that
#: lost history rather than as a bookkeeping slip -- which is exactly how migration 0010 arrived.
MIGRATION_COUNT = len(default_migrations())


@pytest.fixture
def db_path(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "data" / "genealogy.db"
    init_database(path)
    yield path


@pytest.fixture
def db(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def insert(conn: sqlite3.Connection, table: str, **columns: object) -> None:
    """Insert one row naming every column explicitly — no default may hide a missing value."""
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values()))
    conn.commit()


def seed_provider(conn: sqlite3.Connection, name: str = "MyHeritage") -> str:
    provider_id = new_id(IdPrefix.PROVIDER)
    insert(
        conn,
        "provider",
        id=provider_id,
        name=name,
        kind="trees",
        created_at=STAMP,
    )
    return provider_id


def seed_source(conn: sqlite3.Connection, provider_id: str | None = None) -> str:
    source_id = new_id(IdPrefix.SOURCE)
    insert(
        conn,
        "source",
        id=source_id,
        provider_id=provider_id or seed_provider(conn),
        title="Bautismo, Cambados, 1850",
        citation="Parroquial de San Bartolomeu, libro 12, f.47v",
        retrieved_at=STAMP,
        tier=1,
        created_at=STAMP,
    )
    return source_id


def seed_person(conn: sqlite3.Connection, normalized_name: str = "Xoan Munoz Carballa") -> str:
    person_id = new_id(IdPrefix.PERSON)
    insert(
        conn,
        "person",
        id=person_id,
        normalized_name=normalized_name,
        created_at=STAMP,
    )
    return person_id


def seed_place(conn: sqlite3.Connection, label: str = "Cambados", qid: str | None = None) -> str:
    place_id = new_id(IdPrefix.PLACE)
    insert(
        conn,
        "place",
        id=place_id,
        label=label,
        label_folded=label.casefold(),
        authority_id=qid,
        created_at=STAMP,
    )
    return place_id


def version_count(path: Path) -> int:
    conn = connect(path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0])
    finally:
        conn.close()


# ------------------------------------------------------------------ connection setup


def test_init_creates_every_expected_table(db: sqlite3.Connection) -> None:
    assert table_names(db) == EXPECTED_TABLES


def test_record_tables_exclude_the_derived_search_indexes(db: sqlite3.Connection) -> None:
    """Backup and row counts must see records, not the index built on top of them.

    Asserted from both sides on purpose: a helper that quietly started including shadow tables would
    write an archive full of index internals, and one that dropped a real table would restore a
    database missing somebody's ancestors.
    """
    assert record_table_names(db) == RECORD_TABLES
    assert search_index_table_names(db) == SEARCH_INDEX_TABLES
    assert SEARCH_INDEX_TABLES.isdisjoint(record_table_names(db))


def test_connect_creates_missing_parent_directories(tmp_path: Path) -> None:
    nested = tmp_path / "deep" / "nested" / "genealogy.db"
    init_database(nested)
    assert nested.exists()


def test_wal_mode_is_active(db: sqlite3.Connection) -> None:
    """WAL is what lets the UI read while an import writes (SPEC §13)."""
    assert journal_mode(db) == "wal"


def test_foreign_keys_are_enforced_on_every_connection(db_path: Path) -> None:
    # SQLite defaults FK enforcement OFF per connection: forgetting this disables every rule above.
    conn = connect(db_path)
    try:
        assert foreign_keys_enabled(conn) is True
    finally:
        conn.close()


def test_busy_timeout_lets_concurrent_writers_wait(db: sqlite3.Connection) -> None:
    """An import holding the write lock must make the UI wait, not crash (SPEC §13)."""
    assert busy_timeout_ms(db) >= 5000


def test_synchronous_full_survives_power_loss(db: sqlite3.Connection) -> None:
    """FULL (=2), not WAL's usual NORMAL: this database holds irreplaceable research."""
    assert synchronous_level(db) == 2


def test_in_memory_databases_are_refused() -> None:
    """WAL cannot be enabled on `:memory:`, so the durability promises do not hold there.

    Refusing is deliberate: a test that quietly ran against a memory database would exercise
    guarantees production does not have. Tests use temporary files instead.
    """
    with pytest.raises(EngineError, match="WAL"):
        connect(":memory:")


def test_configure_refuses_a_connection_that_is_already_writing(tmp_path: Path) -> None:
    """`PRAGMA foreign_keys` is a no-op inside an open transaction, so a connection handed to
    `configure` mid-write would come back with its integrity rules silently off while looking
    configured. The foreign-key check runs before the other pragmas precisely so this is caught
    rather than reported as a raw sqlite error from a later pragma (SPEC §6 rule 5)."""
    conn = connect(tmp_path / "midwrite.db")
    try:
        conn.execute("PRAGMA foreign_keys=OFF")  # as a bulk writer would before loading rows
        conn.execute("BEGIN")
        with pytest.raises(EngineError, match="foreign keys could not be enabled"):
            configure(conn)
        assert foreign_keys_enabled(conn) is False, "the refusal must not pretend the rule is on"
    finally:
        conn.close()


def test_rows_come_back_by_name_not_by_position(db: sqlite3.Connection) -> None:
    person_id = seed_person(db, "Muñoz Wójcik Lefèvre")
    row = db.execute("SELECT normalized_name FROM person WHERE id = ?", (person_id,)).fetchone()
    assert row["normalized_name"] == "Muñoz Wójcik Lefèvre"


# ------------------------------------------------------------------ foreign keys bite


def test_evidence_without_a_source_is_rejected_by_the_database(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "evidence",
            id=new_id(IdPrefix.EVIDENCE),
            source_id=new_id(IdPrefix.SOURCE),  # never inserted
            evidence_type="birth_date",
            extracted_text="nacio a los tres dias del mes de marzo",
            created_at=STAMP,
        )


def test_claim_without_a_subject_person_is_rejected(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "claim",
            id=new_id(IdPrefix.CLAIM),
            claim_type="parent_child",
            subject_person_id=new_id(IdPrefix.PERSON),
            created_at=STAMP,
        )


def test_claim_role_cannot_point_at_a_missing_parent(db: sqlite3.Connection) -> None:
    child = seed_person(db, "Rosa de la Vega")
    claim_id = new_id(IdPrefix.CLAIM)
    insert(
        db,
        "claim",
        id=claim_id,
        claim_type="parent_child",
        subject_person_id=child,
        created_at=STAMP,
    )
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "claim_role",
            claim_id=claim_id,
            person_id=new_id(IdPrefix.PERSON),  # candidate parent does not exist
            role="parent",
        )


def test_two_competing_parent_sets_coexist_on_one_child(db: sqlite3.Connection) -> None:
    """The reason claims are reified (SPEC §4): both hypotheses must be storable at once."""
    child = seed_person(db, "Rosa de la Vega")
    candidate_parents = [seed_person(db, "Manuel de la Vega"), seed_person(db, "Xose Otero")]
    for parent in candidate_parents:
        claim_id = new_id(IdPrefix.CLAIM)
        insert(
            db,
            "claim",
            id=claim_id,
            claim_type="parent_child",
            subject_person_id=child,
            created_at=STAMP,
        )
        insert(db, "claim_role", claim_id=claim_id, person_id=child, role="child")
        insert(db, "claim_role", claim_id=claim_id, person_id=parent, role="parent")

    counted = db.execute("SELECT COUNT(*) AS n FROM claim_role WHERE role = 'parent'").fetchone()
    assert counted["n"] == 2


def test_deleting_a_provider_with_sources_is_refused_not_cascaded(db: sqlite3.Connection) -> None:
    provider_id = seed_provider(db)
    seed_source(db, provider_id)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM provider WHERE id = ?", (provider_id,))


def test_no_foreign_key_in_the_schema_cascades(db: sqlite3.Connection) -> None:
    """One CASCADE anywhere would let a single delete erase provenance (SPEC §12 "Never")."""
    offenders: list[str] = []
    for table in sorted(EXPECTED_TABLES):
        rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        offenders += [
            f"{table}.{row['table']} -> {row['on_delete']}"
            for row in rows
            if str(row["on_delete"]).upper() != "RESTRICT"
        ]
    assert offenders == []


def test_schema_has_no_dangling_references(db: sqlite3.Connection) -> None:
    assert foreign_key_check(db) == ()


# ------------------------------------------------------------------ CHECK constraints


def test_blank_citation_is_rejected_at_the_database_level(db: sqlite3.Connection) -> None:
    """A source nobody can cite is not a source, and the UI is not the only door (SPEC §4)."""
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "source",
            id=new_id(IdPrefix.SOURCE),
            provider_id=seed_provider(db),
            title="Untitled parish book",
            citation="   ",
            retrieved_at=STAMP,
            tier=1,
        )


def test_blank_evidence_text_is_rejected(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "evidence",
            id=new_id(IdPrefix.EVIDENCE),
            source_id=seed_source(db),
            evidence_type="birth_date",
            extracted_text="",
            created_at=STAMP,
        )


def test_person_requires_a_searchable_name(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "person",
            id=new_id(IdPrefix.PERSON),
            normalized_name=" ",
            created_at=STAMP,
        )


@pytest.mark.parametrize("confidence", [-1, 101, 1000])
def test_confidence_outside_zero_to_hundred_is_rejected(
    db: sqlite3.Connection, confidence: int
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "evidence",
            id=new_id(IdPrefix.EVIDENCE),
            source_id=seed_source(db),
            evidence_type="birth_date",
            extracted_text="a los tres dias",
            confidence=confidence,
            created_at=STAMP,
        )


def test_confidence_may_stay_null_when_nobody_scored_it(db: sqlite3.Connection) -> None:
    """Unknown is a state of research, not a zero (SPEC §5)."""
    insert(
        db,
        "evidence",
        id=new_id(IdPrefix.EVIDENCE),
        source_id=seed_source(db),
        evidence_type="residence",
        extracted_text="vecino de Ribadumia",
        created_at=STAMP,
    )
    assert db.execute("SELECT confidence FROM evidence").fetchone()["confidence"] is None


def test_jurisdiction_span_cannot_run_backwards(db: sqlite3.Connection) -> None:
    place_id = seed_place(db, "San Xoan de Cambados")
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "jurisdiction_assertion",
            place_id=place_id,
            parent_label="Cambados",
            level="concello",
            from_year=1950,
            to_year=1900,
        )


def test_media_object_must_point_at_a_file_or_a_url(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "media_object",
            id=new_id(IdPrefix.MEDIA),
            mime_type="image/jpeg",
            sha256="0" * 64,
            created_at=STAMP,
        )


def test_remote_media_keeps_its_url_as_provenance(db: sqlite3.Connection) -> None:
    """MyHeritage serves images over https; the URL survives local caching (SPEC §4)."""
    media_id = new_id(IdPrefix.MEDIA)
    insert(
        db,
        "media_object",
        id=media_id,
        url="https://cdn.example.invalid/scan-1.jpg",
        mime_type="image/jpeg",
        sha256="0" * 64,
        created_at=STAMP,
    )
    row = db.execute("SELECT path, url FROM media_object WHERE id = ?", (media_id,)).fetchone()
    assert row["path"] is None
    assert str(row["url"]).startswith("https://")


def test_identical_content_hash_is_not_stored_twice(db: sqlite3.Connection) -> None:
    digest = "a" * 64
    fields = {"mime_type": "image/jpeg", "sha256": digest, "created_at": STAMP}
    insert(db, "media_object", id=new_id(IdPrefix.MEDIA), path="data/media/scan.jpg", **fields)
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "media_object",
            id=new_id(IdPrefix.MEDIA),
            path="data/media/copy-of-scan.jpg",
            **fields,
        )


# ------------------------------------------------------------------ places and chains


def test_one_qid_cannot_own_two_place_rows(db: sqlite3.Connection) -> None:
    """Two rows for one qid would split every tree that joins on the authority id."""
    seed_place(db, "Ribeira", qid="Q1645287")
    with pytest.raises(sqlite3.IntegrityError):
        insert(
            db,
            "place",
            id=new_id(IdPrefix.PLACE),
            label="Ribeira (duplicate)",
            label_folded="ribeira (duplicate)",
            authority_id="Q1645287",
            created_at=STAMP,
        )


def test_places_without_authority_ids_are_not_treated_as_duplicates(db: sqlite3.Connection) -> None:
    """Most records start unresolved; NULL qids must not collide with each other."""
    for label in ("Cambados", "Cambados (parroquia)", "Cambados?"):
        seed_place(db, label)
    assert db.execute("SELECT COUNT(*) AS n FROM place").fetchone()["n"] == 3


def test_dated_jurisdiction_links_are_queryable_as_rows(db: sqlite3.Connection) -> None:
    """Chains are rows, not a JSON blob — containment has to be answerable in SQL (Task 0.8)."""
    place_id = seed_place(db, "San Xoan de Cambados")
    insert(
        db,
        "jurisdiction_assertion",
        place_id=place_id,
        parent_label="Cambados",
        level="concello",
        from_year=None,
        to_year=1936,
    )
    insert(
        db,
        "jurisdiction_assertion",
        place_id=place_id,
        parent_label="Meis",
        level="concello",
        from_year=1936,
        to_year=None,
    )
    rows = db.execute(
        "SELECT parent_label FROM jurisdiction_assertion WHERE place_id = ?"
        " ORDER BY from_year NULLS FIRST",
        (place_id,),
    ).fetchall()
    assert [row["parent_label"] for row in rows] == ["Cambados", "Meis"]


def test_identical_jurisdiction_link_is_not_stored_twice_even_with_open_years(
    db: sqlite3.Connection,
) -> None:
    """NULL years must not open a hole in the duplicate guard — NULLs compare as distinct."""
    place_id = seed_place(db, "San Xoan de Cambados")
    fields = {"place_id": place_id, "parent_label": "Cambados", "level": "concello"}
    insert(db, "jurisdiction_assertion", **fields)
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "jurisdiction_assertion", **fields)


def test_unresolved_place_strings_have_their_own_table(db: sqlite3.Connection) -> None:
    """SPEC §4 keeps candidates out of `place`: tracked for resolution, never discarded."""
    candidate_id = new_id(IdPrefix.PLACE_CANDIDATE)
    insert(
        db,
        "place_candidate",
        id=candidate_id,
        raw="lugar do ayuntamiento de Cambados",
        components_json='["Cambados"]',
        reason="no level named in the string",
        created_at=STAMP,
    )
    row = db.execute(
        "SELECT resolved_place_id FROM place_candidate WHERE id = ?",
        (candidate_id,),
    ).fetchone()
    assert row["resolved_place_id"] is None


def test_a_candidate_is_not_recorded_as_a_place(db: sqlite3.Connection) -> None:
    raw = "O Grove"
    insert(
        db,
        "place_candidate",
        id=new_id(IdPrefix.PLACE_CANDIDATE),
        raw=raw,
        created_at=STAMP,
    )
    count = db.execute("SELECT COUNT(*) AS n FROM place WHERE label = ?", (raw,)).fetchone()
    assert count["n"] == 0


# ------------------------------------------------------------------ import identity


def test_external_ref_makes_re_import_update_instead_of_duplicate(db: sqlite3.Connection) -> None:
    """MyHeritage writes `_UID`; re-import must find the row it created (SPEC §4)."""
    provider_id = seed_provider(db)
    original = seed_person(db, "Xoan Munoz")
    replacement = seed_person(db, "Rosa Otero")
    statement = (
        "INSERT INTO external_ref (provider_id, tag, value, entity_id) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(provider_id, tag, value) DO UPDATE SET entity_id = excluded.entity_id"
    )
    db.execute(statement, (provider_id, "_UID", "0123456789ABCDEF", original))
    db.execute(statement, (provider_id, "_UID", "0123456789ABCDEF", replacement))
    db.commit()

    rows = db.execute("SELECT entity_id FROM external_ref").fetchall()
    assert [row["entity_id"] for row in rows] == [replacement]


def test_external_refs_are_scoped_per_provider(db: sqlite3.Connection) -> None:
    """Two producers may mint the same id; neither owns the other's."""
    person_id = seed_person(db)
    for name in ("MyHeritage", "FamilySearch"):
        insert(
            db,
            "external_ref",
            provider_id=seed_provider(db, name),
            tag="_UID",
            value="SAME-VALUE",
            entity_id=person_id,
        )
    assert db.execute("SELECT COUNT(*) AS n FROM external_ref").fetchone()["n"] == 2


# ------------------------------------------------------------------ audit trail shape


def seed_provenance(db: sqlite3.Connection, action: str = "created") -> str:
    entry_id = new_id(IdPrefix.PROVENANCE_EVENT)
    insert(
        db,
        "provenance_log",
        id=entry_id,
        at=STAMP,
        actor_kind="user",
        action=action,
        entity_id=seed_person(db),
        prev_link="genesis",
    )
    return entry_id


def test_provenance_log_refuses_updates(db: sqlite3.Connection) -> None:
    entry_id = seed_provenance(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "UPDATE provenance_log SET reason = 'edited after the fact' WHERE id = ?",
            (entry_id,),
        )


def test_provenance_log_refuses_deletes(db: sqlite3.Connection) -> None:
    entry_id = seed_provenance(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM provenance_log WHERE id = ?", (entry_id,))


def test_provenance_entries_keep_insertion_order(db: sqlite3.Connection) -> None:
    person_id = seed_person(db)
    for action in ("created", "updated", "status_changed"):
        insert(
            db,
            "provenance_log",
            id=new_id(IdPrefix.PROVENANCE_EVENT),
            at=STAMP,
            actor_kind="user",
            action=action,
            entity_id=person_id,
            prev_link="genesis",
        )
    rows = db.execute("SELECT action FROM provenance_log ORDER BY seq").fetchall()
    assert [row["action"] for row in rows] == ["created", "updated", "status_changed"]


def test_provenance_payloads_are_stored_next_to_their_hashes(db: sqlite3.Connection) -> None:
    """Hashes prove tampering; the payloads are what let you read history (SPEC §4, decision 2)."""
    insert(
        db,
        "provenance_log",
        id=new_id(IdPrefix.PROVENANCE_EVENT),
        at=STAMP,
        actor_kind="ai_suggestion",
        action="created",
        entity_id=seed_person(db),
        before_json=None,
        after_json='{"normalized_name": "Xoan Munoz"}',
        prev_link="genesis",
    )
    row = db.execute("SELECT actor_kind, after_json FROM provenance_log").fetchone()
    assert row["actor_kind"] == "ai_suggestion"
    assert "Xoan Munoz" in str(row["after_json"])


# ------------------------------------------------------------------ traversal support


def index_columns(db: sqlite3.Connection, table: str) -> list[list[str]]:
    """Columns of every index on a table, for asserting the traversal paths are covered."""
    names = [row["name"] for row in db.execute(f"PRAGMA index_list({table})")]
    return [[info["name"] for info in db.execute(f"PRAGMA index_info({name})")] for name in names]


def test_claim_roles_are_indexed_from_the_person_side(db: sqlite3.Connection) -> None:
    """Descendant queries start at a person; without this index every walk is a full scan."""
    assert ["person_id"] in index_columns(db, "claim_role")


def test_events_attach_people_through_roles_like_claims_do(db: sqlite3.Connection) -> None:
    """One pattern for role edges, so marriage and witness/godparent stay representable (M5)."""
    event_id = new_id(IdPrefix.EVENT)
    spouse_a = seed_person(db, "Xoan Munoz")
    spouse_b = seed_person(db, "Rosa Carballa")
    insert(
        db,
        "event",
        id=event_id,
        type="Marriage",
        date="12 FEB 1874",
        created_at=STAMP,
    )
    insert(db, "event_participant", event_id=event_id, person_id=spouse_a, role="spouse")
    insert(db, "event_participant", event_id=event_id, person_id=spouse_b, role="spouse")

    counted = db.execute(
        "SELECT COUNT(*) AS n FROM event_participant WHERE event_id = ?", (event_id,)
    ).fetchone()
    assert counted["n"] == 2


# ------------------------------------------------------------------ CLI surface


def test_db_init_command_creates_a_migrated_database(tmp_path: Path) -> None:
    target = tmp_path / "data" / "genealogy.db"
    assert main(["db", "init", "--db", str(target)]) == EXIT_OK
    assert target.exists()
    conn = connect(target)
    try:
        assert table_names(conn) == EXPECTED_TABLES
    finally:
        conn.close()


def test_db_init_is_idempotent(tmp_path: Path) -> None:
    """Running it twice must not error and must not re-apply anything."""
    target = tmp_path / "genealogy.db"
    assert main(["db", "init", "--db", str(target)]) == EXIT_OK
    applied_once = version_count(target)
    assert main(["db", "init", "--db", str(target)]) == EXIT_OK
    assert version_count(target) == applied_once


# ------------------------------------------------------------------ snapshot (SPEC §12)


def test_snapshot_is_a_readable_database_of_its_own(db_path: Path) -> None:
    """`gpro db backup` is Task 0.9; migrations still need a pre-migration copy today."""
    conn = connect(db_path)
    try:
        seed_person(conn, "Xoan Munoz Carballa")
        copied = snapshot(conn, db_path.parent / "backups")
    finally:
        conn.close()

    assert copied.exists()
    other = connect(copied)
    try:
        assert table_names(other) == EXPECTED_TABLES
        assert version_count(copied) == MIGRATION_COUNT
    finally:
        other.close()


def test_snapshot_replaces_an_existing_file_of_the_same_name(db_path: Path) -> None:
    """A retried migration reuses its versioned name; the newer copy must win, not error."""
    conn = connect(db_path)
    try:
        backups = db_path.parent / "backups"
        snapshot(conn, backups, name="pre-migration-0002.db")
        copied = snapshot(conn, backups, name="pre-migration-0002.db")
    finally:
        conn.close()

    assert copied.exists()
    assert version_count(copied) == MIGRATION_COUNT


def test_snapshot_carries_the_data_written_before_it(db_path: Path) -> None:
    target = db_path.parent / "backups" / "pre-change.db"
    conn = connect(db_path)
    try:
        seed_person(conn, "Before the change")
        copied = snapshot(conn, target.parent, name="pre-change.db")
    finally:
        conn.close()

    other = connect(copied)
    try:
        rows = other.execute("SELECT normalized_name FROM person").fetchall()
        names = [row["normalized_name"] for row in rows]
    finally:
        other.close()
    assert names == ["Before the change"]
