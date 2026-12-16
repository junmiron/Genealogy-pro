"""The research queue's records: the migration lands, round-trips, and survives a backup."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome
from genealogy_pro.storage.engine import connect, snapshot, table_names
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.research_runs import ResearchRunError, ResearchRunRepository


@pytest.fixture()
def repo(tmp_path: Path) -> Iterator[tuple[ResearchRunRepository, sqlite3.Connection, Path]]:
    db = tmp_path / "runs.db"
    init_database(db)
    conn = connect(db)
    try:
        yield ResearchRunRepository(conn), conn, db
    finally:
        conn.close()


def test_the_migration_creates_the_run_item_and_log_tables(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    _, conn, _ = repo
    assert {"research_run", "research_run_item", "research_run_log"} <= table_names(conn)


def test_a_run_and_its_item_round_trip(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, _, _ = repo
    run = runs.create_run(note="first pass")
    item = runs.add_item(
        run.id,
        source_id="cemla",
        search_key="cemla|miron|1884-1944",
        surnames=("miron", "mirón"),
        person_ids=("PER-1", "PER-2"),
        year_from=1884,
        year_to=1944,
    )

    assert runs.run(run.id).note == "first pass"
    stored = runs.item(item.id)
    assert stored is not None
    assert stored.surnames == ("miron", "mirón")
    assert stored.person_ids == ("PER-1", "PER-2")
    assert (stored.year_from, stored.year_to) == (1884, 1944)
    assert stored.state is ResearchItemState.PENDING
    assert [entry.id for entry in runs.items(run.id)] == [item.id]


def test_the_same_search_appears_once_per_run(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, _, _ = repo
    first = runs.create_run()
    second = runs.create_run()
    key = "cemla|miron|1884-1944"
    runs.add_item(
        first.id, source_id="cemla", search_key=key, surnames=("miron",), person_ids=("PER-1",)
    )

    with pytest.raises(ResearchRunError, match="already queued"):
        runs.add_item(
            first.id, source_id="cemla", search_key=key, surnames=("miron",), person_ids=("PER-2",)
        )

    # A later run may queue the same search; the log decides whether it should.
    runs.add_item(
        second.id, source_id="cemla", search_key=key, surnames=("miron",), person_ids=("PER-2",)
    )


def test_an_item_needs_its_parts(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, _, _ = repo
    run = runs.create_run()
    with pytest.raises(ResearchRunError):
        runs.add_item(run.id, source_id="", search_key="k", surnames=("m",), person_ids=("PER-1",))
    with pytest.raises(ResearchRunError):
        runs.add_item(run.id, source_id="s", search_key="", surnames=("m",), person_ids=("PER-1",))
    with pytest.raises(ResearchRunError):
        runs.add_item(run.id, source_id="s", search_key="k", surnames=(), person_ids=("PER-1",))
    with pytest.raises(ResearchRunError):
        runs.add_item(
            "RUN-missing", source_id="s", search_key="k", surnames=("m",), person_ids=("PER-1",)
        )


def test_an_item_state_changes_with_its_reason(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, _, _ = repo
    item = runs.add_item(
        runs.create_run().id,
        source_id="cemla",
        search_key="k",
        surnames=("m",),
        person_ids=("PER-1",),
    )
    updated = runs.set_item_state(item.id, ResearchItemState.WAITING_USER, "needs a captcha")
    assert updated.state is ResearchItemState.WAITING_USER
    assert updated.state_reason == "needs a captcha"
    with pytest.raises(ResearchRunError):
        runs.set_item_state("RIT-missing", ResearchItemState.FAILED)


def test_a_finished_search_is_not_queued_again_but_a_failure_is(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, _, _ = repo
    runs.record_log(
        search_key="found", source_id="cemla", terms="MIRON", outcome=ResearchLogOutcome.FOUND
    )
    runs.record_log(
        search_key="empty",
        source_id="cemla",
        terms="MIRON",
        outcome=ResearchLogOutcome.NOTHING_FOUND,
    )
    runs.record_log(
        search_key="broken", source_id="cemla", terms="MIRON", outcome=ResearchLogOutcome.FAILED
    )

    assert runs.is_finished("found") is True
    assert runs.is_finished("empty") is True, "nothing found is an answer, not an absence"
    assert runs.is_finished("broken") is False, "a failure stays eligible to run"
    assert runs.is_finished("never-searched") is False

    # The latest entry decides: a later success retires an earlier failure.
    runs.record_log(
        search_key="broken", source_id="cemla", terms="MIRON", outcome=ResearchLogOutcome.FOUND
    )
    assert runs.is_finished("broken") is True
    assert len(runs.log_entries("broken")) == 2


def test_a_run_with_items_cannot_be_deleted(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, conn, _ = repo
    run = runs.create_run()
    item = runs.add_item(
        run.id, source_id="s", search_key="k", surnames=("m",), person_ids=("PER-1",)
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM research_run WHERE id = ?", (run.id,))
    conn.execute("DELETE FROM research_run_item WHERE id = ?", (item.id,))
    conn.execute("DELETE FROM research_run WHERE id = ?", (run.id,))
    assert runs.item(item.id) is None


def test_a_backup_keeps_the_queue(
    repo: tuple[ResearchRunRepository, sqlite3.Connection, Path],
) -> None:
    runs, conn, _ = repo
    item = runs.add_item(
        runs.create_run(note="kept").id,
        source_id="cemla",
        search_key="k",
        surnames=("miron",),
        person_ids=("PER-1",),
    )
    runs.record_log(
        search_key="k", source_id="cemla", terms="MIRON", outcome=ResearchLogOutcome.FOUND
    )
    copy = snapshot(conn, Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent)

    restored = connect(copy)
    try:
        row = restored.execute(
            "SELECT search_key FROM research_run_item WHERE id = ?", (item.id,)
        ).fetchone()
        assert row is not None and row["search_key"] == "k"
        assert (
            restored.execute(
                "SELECT outcome FROM research_run_log WHERE search_key = 'k'"
            ).fetchone()["outcome"]
            == "found"
        )
    finally:
        restored.close()
