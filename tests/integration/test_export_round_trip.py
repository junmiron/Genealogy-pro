"""Import, export, import again: the same model comes out (Task 1.6, M1 acceptance 1).

Two directions of the same claim. A fresh database fed the exported bytes must hold the same
research model as one fed the original, compared with every surrogate id replaced by the value the
importer keys on. And on a file where every record is identified, re-importing the export must write
nothing at all -- which only holds if the export kept the `_UID` lines the importer matches on.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from genealogy_pro.gedcom.importer import ImportRequest, ImportResult, import_gedcom
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.serialize.document import serialize
from genealogy_pro.gedcom.tokenizer import tokenize
from genealogy_pro.storage.engine import connect, foreign_key_check, record_table_names
from genealogy_pro.storage.migrator import init_database

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)
MOMENT = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)
I3_UID_LINE = b"1 _UID 11111111-2222-4333-8444-555555555555\r\n"


def imported(database: Path, data: bytes) -> sqlite3.Connection:
    init_database(database)
    connection = connect(database)
    import_gedcom(
        connection,
        ImportRequest(data=data, file_name="profile.ged", retrieved_at=MOMENT),
    )
    return connection


def fully_identified() -> bytes:
    """The fixture with a `_UID` on the one record that states none, so a re-import is a no-op."""
    data = FIXTURE.read_bytes()
    original = b"0 @I3@ INDI\r\n1 RIN 3\r\n"
    assert original in data
    return data.replace(original, b"0 @I3@ INDI\r\n" + I3_UID_LINE + b"1 RIN 3\r\n")


def export(data: bytes) -> bytes:
    return serialize(parse(tokenize(data)))


# ------------------------------------------------------------------ the model, id-free


def rows(db: sqlite3.Connection, sql: str) -> list[tuple[object, ...]]:
    """Rows in a stable order; a claim with no date sorts next to its siblings without one."""
    return sorted(
        (tuple(row) for row in db.execute(sql)),
        key=lambda row: tuple(repr(value) for value in row),
    )


def model(db: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    """The research model keyed by content and by the names a person is known by.

    Surrogate ids are minted per import, so they cannot appear here; every reference is expressed
    through the person's normalized name or the claim's own content, which is what makes the two
    databases comparable at all.
    """
    claim_key = (
        "SELECT p.normalized_name, c.claim_type, c.event_date, c.value"
        " FROM claim c JOIN person p ON p.id = c.subject_person_id"
    )
    return {
        "persons": rows(db, "SELECT normalized_name, given_name, surname, sex FROM person"),
        "name_variants": rows(
            db,
            "SELECT p.normalized_name, v.variant_name, v.kind"
            " FROM name_variant v JOIN person p ON p.id = v.person_id",
        ),
        "claims": rows(db, claim_key),
        "claim_roles": rows(
            db,
            "SELECT p.normalized_name, c.claim_type, c.event_date, c.value, r.role,"
            " q.normalized_name"
            " FROM claim_role r"
            " JOIN claim c ON c.id = r.claim_id"
            " JOIN person p ON p.id = c.subject_person_id"
            " JOIN person q ON q.id = r.person_id",
        ),
        "sources": rows(db, "SELECT title, tier FROM source"),
        "evidence": rows(
            db,
            "SELECT s.title, e.evidence_type, e.extracted_text"
            " FROM evidence e JOIN source s ON s.id = e.source_id",
        ),
        "supports": rows(
            db,
            "SELECT p.normalized_name, c.claim_type, c.event_date, c.value, s.title,"
            " e.extracted_text, cs.quality, cs.analysis_note"
            " FROM claim_support cs"
            " JOIN claim c ON c.id = cs.claim_id"
            " JOIN person p ON p.id = c.subject_person_id"
            " JOIN evidence e ON e.id = cs.evidence_id"
            " JOIN source s ON s.id = e.source_id",
        ),
        "media": rows(db, "SELECT url, mime_type, sha256 FROM media_object"),
        "place_candidates": rows(db, "SELECT raw FROM place_candidate"),
        "identity_keys": rows(db, "SELECT tag, value, substr(entity_id, 1, 3) FROM external_ref"),
    }


def test_import_export_import_yields_the_same_model(tmp_path: Path) -> None:
    """The exported bytes carry everything the import wrote, ids aside."""
    data = FIXTURE.read_bytes()
    exported = export(data)
    assert exported == data

    first = imported(tmp_path / "first.db", data)
    second = imported(tmp_path / "second.db", exported)
    try:
        assert foreign_key_check(first) == ()
        assert foreign_key_check(second) == ()
        assert model(first) == model(second)
        assert model(second)["persons"]  # the comparison is not two empty databases
        assert model(second)["supports"]
    finally:
        first.close()
        second.close()


def test_reimporting_the_export_of_a_fully_identified_file_writes_nothing(tmp_path: Path) -> None:
    """The `_UID` lines the importer matches on survive the export; nothing is duplicated."""
    data = fully_identified()
    exported = export(data)
    assert exported == data

    db = imported(tmp_path / "reimport.db", data)
    try:
        tables = sorted(record_table_names(db))
        before = {
            table: int(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        }
        provenance_before = int(db.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0])

        result: ImportResult = import_gedcom(
            db,
            ImportRequest(data=exported, file_name="exported.ged", retrieved_at=MOMENT),
        )

        assert all(counts.created == 0 and counts.updated == 0 for counts in result.counts.values())
        assert result.counts["person"].reused == 3
        assert {
            table: int(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        } == before
        assert int(db.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0]) == (
            provenance_before
        )
    finally:
        db.close()
