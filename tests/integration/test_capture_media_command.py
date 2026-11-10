"""`gpro capture media` end to end (Task 1.7).

A scan enters the library and the database in one command, is a no-op the second time, and
fails with an exit code a script can trust when the file, the database or the named owner
is not there. Same handler contract as the GEDCOM commands: one readable line, exit 4 for
refusals, exit 0 only when the work actually stands.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_FAILURE, EXIT_OK, main

JPEG = b"\xff\xd8\xff\xe0 fake jpeg bytes"


def init_db(db_path: Path) -> None:
    assert main(["db", "init", "--db", str(db_path)]) == EXIT_OK


def seed_person(db_path: Path, name: str) -> str:
    """One person, inserted directly, so the capture test owns its fixture."""
    person_id = "PER-0f1e2d3c4b5a6978"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        (person_id, name, "2026-10-30T09:00:00+00:00"),
    )
    conn.commit()
    conn.close()
    return person_id


def row_count(db_path: Path, table: str) -> int:
    conn = sqlite3.connect(db_path)
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        conn.close()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "genealogy.db"
    init_db(path)
    return path


def test_a_scan_enters_the_library_and_the_database(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = tmp_path / "acta-bautismo.jpg"
    scan.write_bytes(JPEG)
    library = tmp_path / "media"

    code = main(["capture", "media", str(scan), "--db", str(db_path), "--library", str(library)])
    assert code == EXIT_OK
    out = capsys.readouterr().out
    assert "added" in out and "image/jpeg" in out

    assert row_count(db_path, "media_object") == 1
    stored = list(library.rglob("*.jpg"))
    assert len(stored) == 1
    assert stored[0].read_bytes() == JPEG

    code = main(["capture", "media", str(scan), "--db", str(db_path), "--library", str(library)])
    assert code == EXIT_OK
    assert "already" in capsys.readouterr().out
    assert row_count(db_path, "media_object") == 1
    assert len(list(library.rglob("*.jpg"))) == 1


def test_a_person_named_at_capture_gets_the_photo(db_path: Path, tmp_path: Path) -> None:
    scan = tmp_path / "retrato.png"
    scan.write_bytes(b"\x89PNG fake")
    conn = sqlite3.connect(db_path)
    person_id = "PER-018f3e2a-7c4d-7e9f-a0b1-c2d3e4f5a6b7"
    conn.execute(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        (person_id, "Aurora Núñez", "2026-10-30T09:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    code = main(
        [
            "capture",
            "media",
            str(scan),
            "--db",
            str(db_path),
            "--library",
            str(tmp_path / "media"),
            "--person",
            person_id,
        ]
    )
    assert code == EXIT_OK
    assert row_count(db_path, "media_link") == 1


def test_a_missing_file_exits_4(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "capture",
            "media",
            str(tmp_path / "missing-file.jpg"),
            "--db",
            str(db_path),
            "--library",
            str(tmp_path / "m"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "no file" in capsys.readouterr().err.lower()


def test_a_database_that_does_not_exist_says_what_to_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = tmp_path / "a.jpg"
    scan.write_bytes(JPEG)
    code = main(
        [
            "capture",
            "media",
            str(scan),
            "--db",
            str(tmp_path / "nope.db"),
            "--library",
            str(tmp_path / "m"),
        ]
    )
    assert code == EXIT_FAILURE
    assert "db init" in capsys.readouterr().err


def test_an_unknown_owner_is_refused_without_storing_anything(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = tmp_path / "b.jpg"
    scan.write_bytes(JPEG)
    code = main(
        [
            "capture",
            "media",
            str(scan),
            "--db",
            str(db_path),
            "--library",
            str(tmp_path / "m"),
            "--person",
            "PER-00000000-0000-4000-8000-000000000000",
        ]
    )
    assert code == EXIT_FAILURE
    assert "no live person" in capsys.readouterr().err
    # The bytes may exist in the library; the research row must not.
    assert row_count(db_path, "media_object") == 0


def test_capturing_the_same_file_twice_for_the_same_person_reports_no_second_link(
    db_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The media object is content-addressed, and a link is idempotent. Saying "added" twice would
    make one photograph look like two pieces of evidence (SPEC §6 rule 3: one write, one record)."""
    photo = tmp_path / "acta.jpg"
    photo.write_bytes(JPEG)
    person_id = seed_person(db_path, "Soto, Ramona")

    first = main(["capture", "media", str(photo), "--db", str(db_path), "--person", person_id])
    second = main(["capture", "media", str(photo), "--db", str(db_path), "--person", person_id])

    assert first == EXIT_OK and second == EXIT_OK
    out = capsys.readouterr().out
    assert "already in the library" in out
    assert "link already existed" in out
    assert row_count(db_path, "media_object") == 1
    assert row_count(db_path, "media_link") == 1
