"""`gpro gedcom import` command tests (Task 1.5, slice 8).

The handler is the only path a researcher uses, so these tests pin the three things the command
promises: the same import the integration tests cover, a dry run that writes nothing, and exit 4
whenever the file or database is unusable or a record was skipped for an error finding
(mapping doc §8).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "gedcom"
    / "anonymised"
    / "synthetic_profile.ged"
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "genealogy.db"
    init_database(path)
    return path


def person_count(db_path: Path) -> int:
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM person").fetchone()
        return 0 if row is None else int(row["n"])
    finally:
        conn.close()


def test_import_writes_the_fixture_and_exits_zero(
    db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["gedcom", "import", str(FIXTURE), "--db", str(db_path)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "import complete" in out
    assert "person: 3 created, 0 updated, 0 reused" in out
    assert "RECORD_WITHOUT_UID" in out
    assert "coverage gaps (2 individual(s) with at least one):" in out
    assert person_count(db_path) == 3


def test_dry_run_prints_the_same_report_and_writes_nothing(
    db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["gedcom", "import", str(FIXTURE), "--db", str(db_path), "--dry-run"]) == EXIT_OK

    out = capsys.readouterr().out
    assert "import dry run: nothing written" in out
    assert "person: 3 created, 0 updated, 0 reused" in out
    assert person_count(db_path) == 0


def test_a_missing_database_names_the_command_that_creates_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.db"

    assert main(["gedcom", "import", str(FIXTURE), "--db", str(missing)]) == EXIT_FAILURE

    assert "run `gpro db init` first" in capsys.readouterr().err
    assert not missing.exists()


def test_a_missing_file_exits_failure(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope.ged"

    assert main(["gedcom", "import", str(missing), "--db", str(db_path)]) == EXIT_FAILURE

    assert "cannot read" in capsys.readouterr().err


def test_a_skipped_record_exits_failure_but_keeps_what_it_could_write(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "one_named.ged"
    source.write_bytes(
        (
            "0 HEAD\r\n"
            "1 SOUR MyHeritage (GEDCOM 5.5.1)\r\n"
            "0 @I1@ INDI\r\n"
            "1 _UID aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee\r\n"
            "1 NAME Ana /García/\r\n"
            "0 @I2@ INDI\r\n"
            "1 _UID bbbbbbbb-cccc-4ddd-8eee-ffffffffffff\r\n"
        ).encode()
    )

    assert main(["gedcom", "import", str(source), "--db", str(db_path)]) == EXIT_FAILURE

    out = capsys.readouterr().out
    assert "import complete" in out
    assert "1 error finding(s):" in out
    assert "RECORD_WITHOUT_NAME" in out
    assert person_count(db_path) == 1


def test_an_aborted_file_exits_failure_and_writes_nothing(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty.ged"
    empty.write_bytes(b"")

    assert main(["gedcom", "import", str(empty), "--db", str(db_path)]) == EXIT_FAILURE

    out = capsys.readouterr().out
    assert "import aborted: nothing written" in out
    assert "EMPTY_FILE" in out
    assert person_count(db_path) == 0


def test_a_file_with_no_findings_prints_no_findings_block(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clean = tmp_path / "header_only.ged"
    clean.write_bytes(b"0 HEAD\r\n1 GEDC\r\n2 VERS 5.5.1\r\n")

    assert main(["gedcom", "import", str(clean), "--db", str(db_path)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "finding(s):" not in out
    assert "coverage gaps: none" in out


def test_a_file_that_is_not_a_database_is_reported_not_raised(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    junk = tmp_path / "not.db"
    junk.write_text("not a sqlite database", encoding="utf-8")

    assert main(["gedcom", "import", str(FIXTURE), "--db", str(junk)]) == EXIT_FAILURE

    assert "cannot open" in capsys.readouterr().err


def test_a_retired_identity_is_reported_not_raised(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "person.ged"
    source.write_bytes(
        (
            "0 HEAD\r\n"
            "1 SOUR MyHeritage (GEDCOM 5.5.1)\r\n"
            "0 @I1@ INDI\r\n"
            "1 _UID aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee\r\n"
            "1 NAME Ana /García/\r\n"
        ).encode()
    )
    assert main(["gedcom", "import", str(source), "--db", str(db_path)]) == EXIT_OK
    capsys.readouterr()

    conn = connect(db_path)
    try:
        person_id = conn.execute("SELECT id FROM person").fetchone()["id"]
        PersonRepository(conn).tombstone(
            person_id, reason="merged into a duplicate", at=datetime(2026, 10, 27, tzinfo=UTC)
        )
    finally:
        conn.close()

    assert main(["gedcom", "import", str(source), "--db", str(db_path)]) == EXIT_FAILURE

    assert "retired" in capsys.readouterr().err
