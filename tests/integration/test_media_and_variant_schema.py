"""Schema added by 0006: URL-only media objects and the married-name index.

Both halves of this migration exist because the GEDCOM import found a fact the schema could not hold
(docs/gedcom-domain-mapping.md §7), so the tests assert the facts rather than the DDL: thirty remote
OBJE records must be storable, a content address must still be a real address when one exists, and a
married surname must find the person whose own row carries the other one.

The constraints are exercised through raw SQL, for the reason 0002's tests state: what lives in the
database holds for a restore, a hand-edited file and a future import path, while a test that only
went through Python would prove Python.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import default_migrations, init_database, migrate

STAMP = "2026-10-26T12:00:00+00:00"
HASH = "a" * 64


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = tmp_path / "media.db"
    init_database(database)
    connection = connect(database)
    try:
        yield connection
    finally:
        connection.close()


def insert_media(conn: sqlite3.Connection, media_id: str, **columns: object) -> None:
    values: dict[str, object] = {"id": media_id, "mime_type": "image/jpeg", "created_at": STAMP}
    values.update(columns)
    names = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    conn.execute(f"INSERT INTO media_object ({names}) VALUES ({marks})", tuple(values.values()))


# ------------------------------------------------------------------ Gap A: remote media


def test_many_url_only_media_objects_can_coexist(conn: sqlite3.Connection) -> None:
    """The observed export has 30 of them; the old NOT NULL UNIQUE hash allowed exactly one."""
    for index in range(30):
        insert_media(
            conn, f"m{index}", url=f"https://www.myheritage.com/photos/{index:08d}.jpg", sha256=None
        )
    conn.commit()

    assert conn.execute("SELECT COUNT(*) FROM media_object").fetchone()[0] == 30


def test_a_remote_object_stores_null_rather_than_an_invented_hash(conn: sqlite3.Connection) -> None:
    """NULL is the schema's own word for "nobody stated it" -- here, "no bytes fetched yet"."""
    insert_media(conn, "remote", url="https://example.org/scan.jpg")
    conn.commit()

    assert conn.execute("SELECT sha256 FROM media_object WHERE id = 'remote'").fetchone()[0] is None


def test_a_stated_hash_must_still_be_a_full_content_address(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="sha256"):
        insert_media(conn, "short", path="a.jpg", sha256="abc")


def test_one_content_address_identifies_one_object(conn: sqlite3.Connection) -> None:
    """Nullable must not weaken the rule that matters: one image is one row."""
    insert_media(conn, "first", path="a.jpg", sha256=HASH)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert_media(conn, "second", path="copy-of-a.jpg", sha256=HASH)


def test_a_media_row_still_needs_a_file_or_a_url(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="path IS NOT NULL OR url IS NOT NULL"):
        insert_media(conn, "nowhere")


def test_a_transcript_segment_still_cannot_outlive_its_media(conn: sqlite3.Connection) -> None:
    """The rebuild must not have dropped the FK that keeps segments attached to an object."""
    insert_media(conn, "remote", url="https://example.org/scan.jpg")
    conn.execute(
        "INSERT INTO transcript_segment (id, media_id, text, confidence, created_at)"
        " VALUES ('t1', 'remote', 'fillo de Xoán', 91, ?)",
        (STAMP,),
    )
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM media_object WHERE id = 'remote'")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO transcript_segment (id, media_id, text, confidence, created_at)"
            " VALUES ('t2', 'absent', 'x', 91, ?)",
            (STAMP,),
        )


# ------------------------------------------------------------------ Gap B: married names


def test_a_married_name_is_findable_by_the_index(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at)"
        " VALUES ('p1', 'Pérez Seoane, María', ?)",
        (STAMP,),
    )
    conn.execute(
        "INSERT INTO name_variant (id, person_id, variant_name, kind, created_at)"
        " VALUES ('v1', 'p1', 'López', 'married', ?)",
        (STAMP,),
    )
    conn.commit()

    rows = conn.execute(
        "SELECT nv.person_id FROM name_variant_fts JOIN name_variant nv"
        " ON nv.rowid = name_variant_fts.rowid WHERE name_variant_fts MATCH 'lopez'"
    ).fetchall()
    assert [row[0] for row in rows] == ["p1"]  # typed without the accent, found with it


def test_the_index_follows_the_variant_rows(conn: sqlite3.Connection) -> None:
    """Triggers, not the importer: a hand-written row is indexed exactly like a mapped one."""
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES ('p1', 'Seoane, María', ?)",
        (STAMP,),
    )
    conn.execute(
        "INSERT INTO name_variant (id, person_id, variant_name, kind, created_at)"
        " VALUES ('v1', 'p1', 'López', 'married', ?)",
        (STAMP,),
    )
    conn.commit()
    conn.execute("UPDATE name_variant SET variant_name = 'Fernández' WHERE id = 'v1'")
    conn.commit()

    def matches(term: str) -> int:
        return conn.execute(
            "SELECT COUNT(*) FROM name_variant_fts WHERE name_variant_fts MATCH ?", (term,)
        ).fetchone()[0]

    assert matches("lopez") == 0
    assert matches("fernandez") == 1


# ------------------------------------------------------------------ the upgrade path


def test_an_existing_database_upgrades_with_its_media_and_segments_intact(
    tmp_path: Path,
) -> None:
    """The rebuild copies rows; a migration that lost a photograph would be worse than the gap."""
    database = tmp_path / "old.db"
    init_database(database, migrations=[m for m in default_migrations() if m.version < 6])

    conn = connect(database)
    try:
        insert_media(conn, "local", path="a.jpg", sha256=HASH)
        conn.execute(
            "INSERT INTO transcript_segment (id, media_id, text, confidence, model_id, prompt_hash,"
            " created_at) VALUES ('t1', 'local', 'fillo de Xoán', 91, 'vlm', 'hash', ?)",
            (STAMP,),
        )
        conn.commit()

        report = migrate(conn, default_migrations())

        # Derive what was pending, per the Task 1.2 convention: a later migration must not fail
        # this test for unrelated reasons. What matters here is that the 0006 rebuild rides along.
        assert [item.version for item in report.applied] == [
            m.version for m in default_migrations() if m.version >= 6
        ]
        assert tuple(conn.execute("SELECT id, path, sha256 FROM media_object").fetchone()) == (
            "local",
            "a.jpg",
            HASH,
        )
        assert tuple(
            conn.execute("SELECT id, media_id, text, model_id FROM transcript_segment").fetchone()
        ) == ("t1", "local", "fillo de Xoán", "vlm")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        insert_media(conn, "remote", url="https://example.org/scan.jpg")
        conn.commit()  # and the new shape is in force
    finally:
        conn.close()
