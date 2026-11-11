"""The failure paths of the privacy and report commands (SPEC §11: no dead defensive code).

A GDPR command that cannot open the database must say so and exit 1 — it must not print an empty
dossier and call that a data subject's rights fulfilled. A report command whose output path is a
directory must fail loudly rather than half-write a page. These tests drive each guard through the
real CLI, not a stub.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from genealogy_pro.app import privacy_commands
from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.entities import Person
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "genealogy.db"
    init_database(path)
    conn = connect(path)
    conn.execute(
        "INSERT INTO person (id, normalized_name, given_name, surname, living, created_at,"
        " updated_at) VALUES ('PER-1', 'q, aurora', 'Aurora', 'Q', 'unknown',"
        " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    return path


def test_report_person_without_a_database_says_so(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "nothing.db"
    assert main(["report", "person", "PER-1", "--db", str(missing)]) == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def test_report_argument_without_a_database_says_so(tmp_path: Path, capsys) -> None:
    assert main(["report", "argument", "CLM-1", "--db", str(tmp_path / "gone.db")]) == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def test_report_person_for_an_unknown_person_fails(db: Path, capsys) -> None:
    assert main(["report", "person", "not-a-person", "--db", str(db)]) == EXIT_FAILURE
    assert "no live person" in capsys.readouterr().err


def test_report_argument_for_an_unknown_claim_fails(db: Path, capsys) -> None:
    assert main(["report", "argument", "XYZ-1", "--db", str(db)]) == EXIT_FAILURE
    assert "no live conclusion" in capsys.readouterr().err


def test_report_person_refuses_a_retired_person(db: Path, capsys) -> None:
    assert main(["report", "person", "PER-9999", "--db", str(db)]) == EXIT_FAILURE
    assert "no live person" in capsys.readouterr().err


def test_report_person_refuses_to_write_into_a_directory(db: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "reports.html"
    out.mkdir()
    assert main(["report", "person", "PER-1", "--db", str(db), "--out", str(out)]) == EXIT_FAILURE
    assert "cannot write" in capsys.readouterr().err


def test_report_person_writes_a_file_when_it_can(db: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "reports" / "aurora.html"
    assert main(["report", "person", "PER-1", "--db", str(db), "--out", str(out)]) == EXIT_OK
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    assert "wrote" in capsys.readouterr().out


def test_privacy_export_refuses_a_directory_as_its_output(db: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "dossier.json"
    out.mkdir()
    assert main(["privacy", "export", "PER-1", "--db", str(db), "--out", str(out)]) == EXIT_FAILURE
    assert "cannot write" in capsys.readouterr().err


def test_privacy_export_writes_json_and_csv(db: Path, tmp_path: Path) -> None:
    json_path = tmp_path / "dossier.json"
    csv_path = tmp_path / "dossier.csv"
    assert main(["privacy", "export", "PER-1", "--db", str(db), "--out", str(json_path)]) == EXIT_OK
    assert (
        main(
            [
                "privacy",
                "export",
                "PER-1",
                "--db",
                str(db),
                "--format",
                "csv",
                "--out",
                str(csv_path),
            ]
        )
        == EXIT_OK
    )
    text = json_path.read_text(encoding="utf-8")
    assert '"given_name": "Aurora"' in text, "the export carries the fields the row holds"
    assert "Aurora" in csv_path.read_text(encoding="utf-8")
    assert "person_id" in text and "record_count" in text, "the dossier names its subject and size"


def test_privacy_erase_refuses_a_retired_person(db: Path, capsys) -> None:
    assert main(["privacy", "erase", "PER-1", "--db", str(db)]) == EXIT_OK
    conn = connect(db)
    conn.execute(
        "INSERT INTO person (id, normalized_name, surname, living, created_at, updated_at,"
        " tombstoned_at)"
        " VALUES ('PER-2', 'r, retired', 'R', 'unknown', '2026-01-01T00:00:00+00:00',"
        " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    assert main(["privacy", "erase", "PER-2", "--db", str(db)]) == EXIT_FAILURE
    assert "no live person" in capsys.readouterr().err


def test_privacy_living_reports_undecidable_without_inferring(db: Path, capsys) -> None:
    assert main(["privacy", "living", "--db", str(db), "--year", "2026"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "1 undecidable" in out
    assert "no birth year, no death record" in out, "an undecidable person is named, not guessed"


def _not_a_database(tmp_path: Path) -> Path:
    """A file that exists and is not a SQLite database: the guard has to say so, not crash."""
    path = tmp_path / "corpus.ged"
    path.write_text("0 HEAD\n1 CONC this is not a database\n", encoding="utf-8")
    return path


def test_privacy_living_refuses_a_file_that_is_not_a_database(tmp_path: Path, capsys) -> None:
    assert main(["privacy", "living", "--db", str(_not_a_database(tmp_path))]) == EXIT_FAILURE
    assert "cannot open" in capsys.readouterr().err


def test_privacy_derive_refuses_a_missing_database(tmp_path: Path, capsys) -> None:
    assert main(["privacy", "derive", "--db", str(tmp_path / "gone.db")]) == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def test_privacy_erase_refuses_a_missing_database(tmp_path: Path, capsys) -> None:
    assert main(["privacy", "erase", "PER-1", "--db", str(tmp_path / "gone.db")]) == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def test_privacy_erase_refuses_an_id_that_is_not_a_person_id(db: Path, capsys) -> None:
    assert main(["privacy", "erase", "CLM-1", "--db", str(db)]) == EXIT_FAILURE
    assert "is not a person id" in capsys.readouterr().err


def test_privacy_export_refuses_a_missing_database(tmp_path: Path, capsys) -> None:
    assert main(["privacy", "export", "PER-1", "--db", str(tmp_path / "gone.db")]) == EXIT_FAILURE
    assert "no database at" in capsys.readouterr().err


def _half_migrated_db(tmp_path: Path) -> Path:
    """A database with the person table but no audit tables: a plausible broken migration."""
    path = tmp_path / "broken.db"
    conn = connect(path)
    conn.execute(
        "CREATE TABLE person (id TEXT PRIMARY KEY, normalized_name TEXT, given_name TEXT,"
        " surname TEXT, sex TEXT, birth_year INTEGER, death_year INTEGER, living TEXT,"
        " created_at TEXT, updated_at TEXT, tombstoned_at TEXT)"
    )
    conn.execute(
        "INSERT INTO person (id, normalized_name, given_name, surname, birth_year, living,"
        " created_at, updated_at) VALUES ('PER-1', 'q, aurora', 'Aurora', 'Q', 1958, 'unknown',"
        " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    return path


def test_privacy_living_reports_a_database_it_cannot_read(tmp_path: Path, capsys) -> None:
    assert main(["privacy", "living", "--db", str(_half_migrated_db(tmp_path))]) == EXIT_FAILURE
    assert "the read failed" in capsys.readouterr().err


def test_privacy_export_reports_a_database_it_cannot_read(tmp_path: Path, capsys) -> None:
    assert (
        main(["privacy", "export", "PER-1", "--db", str(_half_migrated_db(tmp_path))])
        == EXIT_FAILURE
    )
    assert "the read failed" in capsys.readouterr().err


def test_privacy_derive_reports_a_write_that_fails(tmp_path: Path, capsys) -> None:
    path = _half_migrated_db(tmp_path)
    assert main(["privacy", "derive", "--year", "2026", "--db", str(path)]) == EXIT_FAILURE
    assert "the write failed" in capsys.readouterr().err


def test_privacy_erase_reports_a_write_that_fails(tmp_path: Path, capsys) -> None:
    path = _half_migrated_db(tmp_path)
    assert main(["privacy", "erase", "PER-1", "--db", str(path)]) == EXIT_FAILURE
    assert "could not write" in capsys.readouterr().err


def test_derive_does_not_write_into_a_retired_person(db: Path, capsys) -> None:
    """A heuristic cannot stamp a row that is out of every live view (SPEC 6 rule 4)."""
    conn = connect(db)
    conn.execute("UPDATE person SET birth_year = 1958 WHERE id = 'PER-1'")
    conn.execute(
        "INSERT INTO person (id, normalized_name, surname, birth_year, living, created_at,"
        " updated_at, tombstoned_at)"
        " VALUES ('PER-3', 'd, dead', 'D', 1900, 'unknown', '2026-01-01T00:00:00+00:00',"
        " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    assert (
        main(["privacy", "derive", "--year", "2026", "--include-retired", "--db", str(db)])
        == EXIT_OK
    )
    out = capsys.readouterr().out
    assert "derived 1 living flag" in out, "only the live person gets a flag written"
    conn = connect(db)
    stored = conn.execute("SELECT living FROM person WHERE id = 'PER-3'").fetchone()[0]
    rows = conn.execute("SELECT count(*) FROM provenance_log WHERE entity_id = 'PER-3'").fetchone()[
        0
    ]
    conn.close()
    assert stored == "unknown", "a retired person is not rewritten"
    assert rows == 0, "no audit trail for a write that never happened"


def test_report_person_refuses_a_file_that_is_not_a_database(tmp_path: Path, capsys) -> None:
    assert (
        main(["report", "person", "PER-1", "--db", str(_not_a_database(tmp_path))]) == EXIT_FAILURE
    )
    assert "cannot open" in capsys.readouterr().err


def test_report_argument_refuses_a_file_that_is_not_a_database(tmp_path: Path, capsys) -> None:
    assert (
        main(["report", "argument", "CLM-1", "--db", str(_not_a_database(tmp_path))])
        == EXIT_FAILURE
    )
    assert "cannot open" in capsys.readouterr().err


def test_privacy_decide_without_a_database_says_so(tmp_path: Path, capsys) -> None:
    assert (
        main(["privacy", "decide", "PER-1", "--yes", "--db", str(tmp_path / "gone.db")])
        == EXIT_FAILURE
    )
    assert "no database at" in capsys.readouterr().err


def test_privacy_decide_on_a_non_database_says_so(tmp_path: Path, capsys) -> None:
    corpus = _not_a_database(tmp_path)
    assert main(["privacy", "decide", "PER-1", "--no", "--db", str(corpus)]) == EXIT_FAILURE
    assert "file is not a database" in capsys.readouterr().err


def test_privacy_decide_on_an_unknown_person_fails(db: Path, capsys) -> None:
    code = main(["privacy", "decide", "PER-777", "--yes", "--db", str(db)])
    assert code == EXIT_FAILURE
    assert "no live person PER-777" in capsys.readouterr().err


def test_privacy_decide_twice_reports_no_change(db: Path, capsys) -> None:
    first = main(["privacy", "decide", "PER-1", "--yes", "--note", "she called", "--db", str(db)])
    assert first == EXIT_OK
    second = main(["privacy", "decide", "PER-1", "--yes", "--db", str(db)])
    assert second == EXIT_OK
    out = capsys.readouterr().out
    assert "already said yes" in out, "repeating a verdict is reported, not silently rewritten"


def test_privacy_decide_reports_a_corrupted_living_value(db: Path, capsys) -> None:
    """A row whose `living` column holds something the vocabulary cannot read.

    The schema has no CHECK on that column, so a hand-edited or badly imported row can carry it.
    The command must name the bad value rather than crash with a traceback.
    """
    conn = connect(db)
    conn.execute(
        "INSERT INTO person (id, normalized_name, living, created_at) VALUES (?, ?, ?, ?)",
        ("PER-BAD", "q, benito", "maybe", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()
    assert main(["privacy", "decide", "PER-BAD", "--yes", "--db", str(db)]) == EXIT_FAILURE
    assert "living" in capsys.readouterr().err


def test_privacy_decide_rolls_back_when_the_write_fails(db: Path, capsys, monkeypatch) -> None:
    """The rollback branch: a write that dies mid-command must not leave a half-applied verdict."""

    def explode(
        self: Any,
        person: Person,
        *,
        reason: str = "",
        at: datetime | None = None,
    ) -> None:
        raise sqlite3.Error("disk full")

    monkeypatch.setattr(privacy_commands.PersonRepository, "update", explode)
    assert main(["privacy", "decide", "PER-1", "--yes", "--db", str(db)]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "the write failed" in err
    conn = connect(db)
    stored = conn.execute("SELECT living FROM person WHERE id = ?", ("PER-1",)).fetchone()[0]
    conn.close()
    assert stored == "unknown", "a failed decide leaves the row exactly as it was"
