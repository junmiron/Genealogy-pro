"""Import progress: SPEC §13's "< 60 s with progress + repair report" has two halves.

The repair report was pinned in Task 1.5. Progress was not -- a 30,000-record file is long enough
that a researcher watching a silent terminal has no way to tell whether the tool is working or
hung. These tests pin when a stage speaks (every 1,000 records, plus its last record), when it
stays silent (a stage too small to be worth watching), and that the heartbeat goes to stderr so the
report on stdout stays pipeable.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genealogy_pro.app.cli import EXIT_OK, main
from genealogy_pro.gedcom.importer import (
    PROGRESS_INTERVAL,
    ImportRequest,
    ProgressStep,
    import_gedcom,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

MOMENT = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)
LARGE = 2_500


def a_tree_of(count: int) -> bytes:
    """A file with `count` individuals, each identified, in the shape a real export has."""
    lines = [
        "0 HEAD",
        "1 SOUR MyHeritage (GEDCOM 5.5.1)",
        "1 GEDCOM",
        "2 VERSION 5.5.1",
        "1 TRLR 0",
    ]
    for index in range(count):
        lines.append(f"0 @I{index}@ INDI")
        lines.append(f"1 _UID {index:08d}-0000-4000-8000-000000000000")
        lines.append(f"1 NAME Given {index % 97} /Surname {index % 53}/")
        lines.append("1 BIRT")
        lines.append(f"2 DATE {1800 + index % 100:04d}-03-12")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


@pytest.fixture
def db_path(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "progress.db"
    init_database(path)
    yield path


def collect(conn: sqlite3.Connection, data: bytes, *, dry_run: bool = False) -> list[ProgressStep]:
    steps: list[ProgressStep] = []
    import_gedcom(
        conn,
        ImportRequest(data=data, file_name="tree.ged", retrieved_at=MOMENT, dry_run=dry_run),
        progress=steps.append,
    )
    return steps


def test_a_long_import_announces_itself_in_thousand_record_chunks(tmp_path: Path) -> None:
    """The researcher sees movement while a big file is being read, not just a report at the end."""
    database = tmp_path / "big.db"
    init_database(database)
    conn = connect(database)
    try:
        steps = collect(conn, a_tree_of(LARGE))
    finally:
        conn.close()

    people = [step for step in steps if step.stage == "people"]
    assert [step.done for step in people] == [1000, 2000, LARGE]
    assert all(step.total == LARGE for step in people), "a chunk must say how far it is through"
    assert steps[0].stage == "records", "the first thing reported is how many records were read"
    assert steps[0].done == LARGE + 1


def test_a_short_file_stays_silent_so_the_report_is_not_buried(tmp_path: Path) -> None:
    """Progress is for waiting. A 35-person tree finishes instantly, and noise buries the report.

    The threshold is the whole design: the target SPEC §13 writes is 30,000 records, so progress
    exists for the case where the import is long enough to need it.
    """
    database = tmp_path / "small.db"
    init_database(database)
    conn = connect(database)
    try:
        data = ("\r\n".join(["0 HEAD", "1 GEDCOM", "2 VERSION 5.5.1", "1 TRLR 0"]) + "\r\n").encode(
            "utf-8"
        )
        steps = collect(conn, data)
    finally:
        conn.close()

    assert steps == []
    assert PROGRESS_INTERVAL == 1_000


def test_progress_reports_for_a_dry_run_too(tmp_path: Path) -> None:
    """A dry run does the same work as a real import, so it earns the same heartbeat."""
    database = tmp_path / "dry.db"
    init_database(database)
    conn = connect(database)
    try:
        steps = collect(conn, a_tree_of(LARGE), dry_run=True)
        written = conn.execute("SELECT COUNT(*) FROM person").fetchone()[0]
    finally:
        conn.close()

    finished = [step for step in steps if step.done == step.total]
    assert [step.stage for step in finished] == ["records", "people", "claims"]
    assert written == 0, "progress is a heartbeat, not a licence to write"


def test_the_cli_prints_progress_on_stderr_and_the_report_on_stdout(
    db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`gpro gedcom import big.ged` shows its heartbeat without polluting the report.

    stdout carries the report a researcher pipes to a file; stderr carries the progress lines. Both
    are checked: the report is still there, and the heartbeat is in the right stream.
    """
    source = db_path.parent / "big.ged"
    source.write_bytes(a_tree_of(LARGE))

    assert main(["gedcom", "import", str(source), "--db", str(db_path)]) == EXIT_OK

    captured = capsys.readouterr()
    assert "import complete" in captured.out
    assert "people: 1000 of" in captured.err
    assert "people: 2500 of" in captured.err
    assert "people" not in captured.out


def test_a_small_file_through_the_cli_prints_no_progress(
    db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "gedcom"
        / "anonymised"
        / "synthetic_profile.ged"
    )
    assert main(["gedcom", "import", str(fixture), "--db", str(db_path)]) == EXIT_OK
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "import complete" in captured.out
