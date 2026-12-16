"""The research queue: runs, their items and the log of every search.

These are operational records, not adjudications: nothing here sets a claim's status or accepts a
result. The log is what stops a finished search from being repeated, so "nothing found" is kept as
deliberately as a result, and a failure stays eligible to run again.

An item's key is the source, the folded surname set and the year window. Two people needing the
same search share one item inside a run, and the log answers "already searched" across runs.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import utc_stamp

#: Outcomes that mean the search is done: it is not queued again unless the user asks.
FINISHED_OUTCOMES: Final[frozenset[ResearchLogOutcome]] = frozenset(
    {ResearchLogOutcome.FOUND, ResearchLogOutcome.NOTHING_FOUND}
)

_ITEM_COLUMNS: Final[str] = (
    "id, run_id, search_key, source_id, surnames_json, year_from, year_to, person_ids_json,"
    " state, state_reason, created_at, updated_at"
)


class ResearchRunError(RuntimeError):
    """A research-queue record could not be written or read."""


class ResearchRunNotFoundError(ResearchRunError):
    """The run an item or a page was asked from does not exist."""


class ResearchItemNotFoundError(ResearchRunError):
    """The item a paste, a confirmation or a state change named does not exist."""


@dataclass(frozen=True, slots=True)
class ResearchRun:
    id: str
    note: str
    created_at: str


@dataclass(frozen=True, slots=True)
class ResearchItem:
    id: str
    run_id: str
    search_key: str
    source_id: str
    surnames: tuple[str, ...]
    year_from: int | None
    year_to: int | None
    person_ids: tuple[str, ...]
    state: ResearchItemState
    state_reason: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ResearchLogEntry:
    id: str
    search_key: str
    source_id: str
    terms: str
    outcome: ResearchLogOutcome
    note: str
    searched_at: str


def _item(row: sqlite3.Row) -> ResearchItem:
    return ResearchItem(
        id=str(row["id"]),
        run_id=str(row["run_id"]),
        search_key=str(row["search_key"]),
        source_id=str(row["source_id"]),
        surnames=tuple(json.loads(row["surnames_json"])),
        year_from=row["year_from"],
        year_to=row["year_to"],
        person_ids=tuple(json.loads(row["person_ids_json"])),
        state=ResearchItemState(row["state"]),
        state_reason=str(row["state_reason"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _log_entry(row: sqlite3.Row) -> ResearchLogEntry:
    return ResearchLogEntry(
        id=str(row["id"]),
        search_key=str(row["search_key"]),
        source_id=str(row["source_id"]),
        terms=str(row["terms"]),
        outcome=ResearchLogOutcome(row["outcome"]),
        note=str(row["note"]),
        searched_at=str(row["searched_at"]),
    )


class ResearchRunRepository:
    """Runs, items and the log, over one connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # -- runs -----------------------------------------------------------------------

    def create_run(self, *, note: str = "") -> ResearchRun:
        run = ResearchRun(id=new_id(IdPrefix.RESEARCH_RUN), note=note, created_at=utc_stamp())
        self._conn.execute(
            "INSERT INTO research_run (id, note, created_at) VALUES (?, ?, ?)",
            (run.id, run.note, run.created_at),
        )
        return run

    def run(self, run_id: str) -> ResearchRun | None:
        row = self._conn.execute(
            "SELECT id, note, created_at FROM research_run WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return ResearchRun(
            id=str(row["id"]), note=str(row["note"]), created_at=str(row["created_at"])
        )

    # -- items ----------------------------------------------------------------------

    def add_item(  # noqa: PLR0913 - each argument is one fact the queue item is keyed by
        self,
        run_id: str,
        *,
        source_id: str,
        search_key: str,
        surnames: tuple[str, ...],
        person_ids: tuple[str, ...],
        year_from: int | None = None,
        year_to: int | None = None,
        state: ResearchItemState = ResearchItemState.PENDING,
        reason: str = "",
    ) -> ResearchItem:
        if not source_id.strip():
            raise ResearchRunError("an item needs a source; an unnamed search cannot be shown")
        if not search_key.strip():
            raise ResearchRunError(
                "an item needs a search key; otherwise it can never be found again"
            )
        if not surnames and state is not ResearchItemState.SKIPPED:
            raise ResearchRunError(
                "an item needs at least one surname spelling; a skipped person has no search"
            )
        if not person_ids:
            raise ResearchRunError("an item needs at least one person it is searched for")
        if self.run(run_id) is None:
            raise ResearchRunNotFoundError(f"no research run {run_id}")
        stamp = utc_stamp()
        item = ResearchItem(
            id=new_id(IdPrefix.RESEARCH_ITEM),
            run_id=run_id,
            search_key=search_key,
            source_id=source_id,
            surnames=tuple(surnames),
            year_from=year_from,
            year_to=year_to,
            person_ids=tuple(person_ids),
            state=state,
            state_reason=reason,
            created_at=stamp,
            updated_at=stamp,
        )
        try:
            self._conn.execute(
                f"INSERT INTO research_run_item ({_ITEM_COLUMNS})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.run_id,
                    item.search_key,
                    item.source_id,
                    json.dumps(list(item.surnames)),
                    item.year_from,
                    item.year_to,
                    json.dumps(list(item.person_ids)),
                    item.state,
                    item.state_reason,
                    item.created_at,
                    item.updated_at,
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ResearchRunError(
                f"the search {search_key!r} is already queued in run {run_id}"
            ) from error
        return item

    def items(
        self,
        run_id: str,
        *,
        state: ResearchItemState | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[ResearchItem, ...]:
        """One page of a run's queue, in the order the queue was built.

        `rowid` is that order: items are written in the planned order (gap kind, tier, source,
        key) and `created_at` is only second-precise, so ordering by it would reshuffle items
        written in the same second by their random ids.
        """
        sql = f"SELECT {_ITEM_COLUMNS} FROM research_run_item WHERE run_id = ?"
        params: list[object] = [run_id]
        if state is not None:
            sql += " AND state = ?"
            params.append(state)
        sql += " ORDER BY rowid"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend((limit, offset))
        elif offset:
            sql += " LIMIT -1 OFFSET ?"
            params.append(offset)
        return tuple(_item(row) for row in self._conn.execute(sql, params))

    def item(self, item_id: str) -> ResearchItem | None:
        row = self._conn.execute(
            f"SELECT {_ITEM_COLUMNS} FROM research_run_item WHERE id = ?", (item_id,)
        ).fetchone()
        return None if row is None else _item(row)

    def set_item_state(
        self, item_id: str, state: ResearchItemState, reason: str = ""
    ) -> ResearchItem:
        cursor = self._conn.execute(
            "UPDATE research_run_item SET state = ?, state_reason = ?, updated_at = ? WHERE id = ?",
            (state, reason, utc_stamp(), item_id),
        )
        if cursor.rowcount == 0:
            raise ResearchItemNotFoundError(f"no research item {item_id}")
        updated = self.item(item_id)
        if updated is None:  # the row was there a moment ago; a concurrent delete is not a state
            raise ResearchItemNotFoundError(f"no research item {item_id}")
        return updated

    # -- the log --------------------------------------------------------------------

    def record_log(
        self,
        *,
        search_key: str,
        source_id: str,
        terms: str,
        outcome: ResearchLogOutcome,
        note: str = "",
    ) -> ResearchLogEntry:
        if not search_key.strip():
            raise ResearchRunError("a log entry needs the search key it answers for")
        entry = ResearchLogEntry(
            id=new_id(IdPrefix.RESEARCH_LOG),
            search_key=search_key,
            source_id=source_id,
            terms=terms,
            outcome=outcome,
            note=note,
            searched_at=utc_stamp(),
        )
        self._conn.execute(
            "INSERT INTO research_run_log (id, search_key, source_id, terms, outcome, note,"
            " searched_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                entry.id,
                entry.search_key,
                entry.source_id,
                entry.terms,
                entry.outcome,
                entry.note,
                entry.searched_at,
            ),
        )
        return entry

    def latest_outcome(self, search_key: str) -> ResearchLogOutcome | None:
        row = self._conn.execute(
            "SELECT outcome FROM research_run_log WHERE search_key = ?"
            " ORDER BY searched_at DESC, rowid DESC LIMIT 1",
            (search_key,),
        ).fetchone()
        return None if row is None else ResearchLogOutcome(row["outcome"])

    def is_finished(self, search_key: str) -> bool:
        """Whether a completed search already answered this key (a failure does not count)."""
        outcome = self.latest_outcome(search_key)
        return outcome is not None and outcome in FINISHED_OUTCOMES

    def log_entries(self, search_key: str) -> tuple[ResearchLogEntry, ...]:
        return tuple(
            _log_entry(row)
            for row in self._conn.execute(
                "SELECT id, search_key, source_id, terms, outcome, note, searched_at"
                " FROM research_run_log WHERE search_key = ? ORDER BY searched_at, rowid",
                (search_key,),
            )
        )
