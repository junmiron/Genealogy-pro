"""`gpro gedcom export` command tests (Task 1.16; SPEC §14 acceptance 6).

The handler is the only way a researcher gets a file out, so these pin what the command promises:
a written file that re-imports, a dry run that writes nothing, a loss report that names what the
format cannot carry, and exit 4 when the database is not there.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.storage.engine import connect, foreign_key_check
from genealogy_pro.storage.migrator import init_database

MOMENT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


@pytest.fixture
def seeded_db(tmp_path: Path) -> Path:
    """A database holding the anonymised fixture, so the export has something real to write."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    try:
        import_gedcom(
            conn,
            ImportRequest(data=FIXTURE.read_bytes(), file_name=FIXTURE.name, retrieved_at=MOMENT),
        )
    finally:
        conn.close()
    return path


def test_export_writes_a_file_the_reader_can_import_again(
    seeded_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "tree.ged"
    assert main(["gedcom", "export", str(out_file), "--db", str(seeded_db)]) == EXIT_OK

    printed = capsys.readouterr().out
    assert "people" in printed and "family records" in printed
    assert "not in the file, and why:" in printed

    text = out_file.read_text(encoding="utf-8")
    assert text.startswith("0 HEAD")
    assert text.endswith("0 TRLR\n")
    assert "1 CHAR UTF-8" in text

    fresh = tmp_path / "again.db"
    init_database(fresh)
    conn = connect(fresh)
    try:
        result = import_gedcom(
            conn,
            ImportRequest(data=out_file.read_bytes(), file_name="tree.ged", retrieved_at=MOMENT),
        )
        assert result.errors == 0
        assert foreign_key_check(conn) == ()
        people = conn.execute("SELECT COUNT(*) FROM person WHERE tombstoned_at IS NULL").fetchone()
        assert int(people[0]) > 0
    finally:
        conn.close()


def test_export_dry_run_writes_nothing_and_names_the_losses(
    seeded_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "never_written.ged"
    conn = connect(seeded_db)
    try:
        keys_before = conn.execute("SELECT COUNT(*) FROM external_ref").fetchone()[0]
        audit_before = conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0]
    finally:
        conn.close()

    assert main(["gedcom", "export", str(out_file), "--db", str(seeded_db), "--dry-run"]) == EXIT_OK

    printed = capsys.readouterr().out
    assert "export dry run: nothing written" in printed
    assert "audit-trail entries" in printed
    assert not out_file.exists()

    conn = connect(seeded_db)
    try:
        # Registering identity keys is a mutation; a dry run performs none.
        assert conn.execute("SELECT COUNT(*) FROM external_ref").fetchone()[0] == keys_before
        assert conn.execute("SELECT COUNT(*) FROM provenance_log").fetchone()[0] == audit_before
    finally:
        conn.close()


def test_export_of_a_missing_database_says_which_command_creates_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["gedcom", "export", str(tmp_path / "out.ged"), "--db", str(tmp_path / "absent.db")]
    )
    assert code == EXIT_FAILURE
    error = capsys.readouterr().err
    assert "no database at" in error
    assert "gpro db init" in error


def test_two_exports_of_the_same_database_are_byte_identical(
    seeded_db: Path, tmp_path: Path
) -> None:
    first = tmp_path / "first.ged"
    second = tmp_path / "second.ged"
    main(["gedcom", "export", str(first), "--db", str(seeded_db)])
    main(["gedcom", "export", str(second), "--db", str(seeded_db)])
    assert first.read_bytes() == second.read_bytes()


def test_export_of_a_file_that_is_not_a_database_names_the_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`gpro db init` created nothing here, and the message says what is actually wrong."""
    not_a_database = tmp_path / "notes.db"
    not_a_database.write_text("just prose", encoding="utf-8")
    code = main(["gedcom", "export", str(tmp_path / "out.ged"), "--db", str(not_a_database)])
    assert code == EXIT_FAILURE
    error = capsys.readouterr().err
    assert "cannot open" in error
    assert not (tmp_path / "out.ged").exists()


def test_export_reports_a_destination_it_cannot_write(
    seeded_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory where a file should be is a failure the researcher is told about, not a crash."""
    blocked = tmp_path / "out.ged"
    blocked.mkdir()
    code = main(["gedcom", "export", str(blocked), "--db", str(seeded_db)])
    assert code == EXIT_FAILURE
    assert "gedcom export" in capsys.readouterr().err


def test_export_reimport_does_not_duplicate_the_people(seeded_db: Path, tmp_path: Path) -> None:
    """SPEC §6 rule 6: the same record twice lands in one place, and `_UID` is what
    makes that true."""
    out_file = tmp_path / "tree.ged"
    main(["gedcom", "export", str(out_file), "--db", str(seeded_db)])

    conn = connect(seeded_db)
    try:
        before = conn.execute("SELECT COUNT(*) FROM person").fetchone()
        result = import_gedcom(
            conn,
            ImportRequest(data=out_file.read_bytes(), file_name="tree.ged", retrieved_at=MOMENT),
        )
        after = conn.execute("SELECT COUNT(*) FROM person").fetchone()
        assert result.errors == 0
        assert int(before[0]) == int(after[0])
    finally:
        conn.close()
