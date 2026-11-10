"""SQLite connection settings, introspection and online snapshots (SPEC.md §3 AD-5, §12).

Stdlib `sqlite3` only: M0 keeps zero runtime dependencies so a confidence score computed today is
byte-reproducible in five years (SPEC §1). The pragmas below are not tuning — each one prevents a
specific way of losing data or lying to the researcher, which is why they are constants rather than
settings a caller may pass.

* ``journal_mode=WAL`` lets the UI read while an import writes (SPEC §13).
* ``synchronous=FULL`` is stricter than WAL's usual NORMAL: this file holds irreplaceable research,
  and a power loss must not cost the last commits.
* ``foreign_keys=ON`` is per-connection in SQLite and defaults to **off**. A connection that forgets
  it silently disables every integrity rule in the schema, so it is set here and verified.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

#: How long a writer waits for the database lock before giving up, instead of crashing mid-import.
DEFAULT_BUSY_TIMEOUT_MS: Final[int] = 5000

#: `PRAGMA synchronous` values, named so the intent survives in test output.
SYNCHRONOUS_OFF: Final[int] = 0
SYNCHRONOUS_NORMAL: Final[int] = 1
SYNCHRONOUS_FULL: Final[int] = 2


class EngineError(RuntimeError):
    """Raised when SQLite cannot provide the guarantees this application is built on."""


def connect(
    path: str | Path,
    *,
    timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    same_thread: bool = True,
) -> sqlite3.Connection:
    """Open ``path`` with integrity pragmas applied and verified.

    Transactions are explicit (``isolation_level=None``): forgetting to begin one must not silently
    invent a transaction boundary around half a write.

    ``same_thread`` is Python's guard against one connection being touched from two threads at
    once. Leave it on: it is the cheapest way to catch a connection escaping its owner. The app
    shell passes ``same_thread=False`` because FastAPI resolves a route's dependency in one worker
    of its thread pool and runs the route body in another, and a per-request connection legitimately
    crosses that boundary (see :mod:`genealogy_pro.app.deps`). SQLite serialises access to a
    single connection, so the crossing is safe; what the guard would catch is a *shared* one.

    Raises:
        EngineError: WAL could not be enabled, or foreign keys did not switch on. Both mean the file
            is on storage where our assumptions do not hold (a network share, for instance), and
            degrading quietly would be worse than refusing to start.
    """
    target = Path(path)
    if str(target) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(target, isolation_level=None, check_same_thread=same_thread)
    conn.row_factory = sqlite3.Row
    configure(conn, timeout_ms=timeout_ms)
    return conn


def configure(conn: sqlite3.Connection, *, timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
    """Apply and verify the pragmas on an open connection."""
    applied_mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    if str(applied_mode).lower() != "wal":
        raise EngineError(
            f"cannot enable WAL mode here (got {applied_mode!r}); refusing to run with a journal "
            "mode that cannot support readers during an import"
        )

    # Foreign keys first, and verified before anything else: SQLite silently ignores this
    # pragma while a transaction is open, so a connection handed over mid-write would carry
    # every integrity rule inert and look healthy.
    conn.execute("PRAGMA foreign_keys=ON")
    if not foreign_keys_enabled(conn):
        raise EngineError(
            "foreign keys could not be enabled; integrity rules would be inert "
            "(SQLite ignores this pragma inside an open transaction)"
        )

    conn.execute("PRAGMA synchronous=FULL")
    conn.execute(f"PRAGMA busy_timeout={int(timeout_ms)}")


# --------------------------------------------------------------------------- introspection


def journal_mode(conn: sqlite3.Connection) -> str:
    """Current journal mode, lower-cased ('wal' once :func:`configure` has run)."""
    return str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()


def synchronous_level(conn: sqlite3.Connection) -> int:
    """0 off, 1 normal, 2 full."""
    return int(conn.execute("PRAGMA synchronous").fetchone()[0])


def busy_timeout_ms(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA busy_timeout").fetchone()[0])


def foreign_keys_enabled(conn: sqlite3.Connection) -> bool:
    """Whether *this* connection enforces foreign keys — SQLite's default is off."""
    return bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])


def table_names(conn: sqlite3.Connection) -> frozenset[str]:
    """User tables only; SQLite's internal ``sqlite_*`` bookkeeping is excluded."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return frozenset(str(row["name"]) for row in rows)


#: Suffixes SQLite appends to each FTS5 table for its shadow tables. `content` exists only when the
#: index keeps its own copy of the text; external-content indexes have none, and listing it costs
#: nothing while classifying both shapes.
FTS5_SHADOW_SUFFIXES: Final[tuple[str, ...]] = ("config", "data", "docsize", "idx", "content")

_FTS5_VIRTUAL_TABLE: Final[re.Pattern[str]] = re.compile(
    r"CREATE\s+VIRTUAL\s+TABLE\s+\"?(?P<name>\w+)\"?\s+USING\s+fts5",
    re.IGNORECASE,
)


def search_index_table_names(conn: sqlite3.Connection) -> frozenset[str]:
    """FTS5 virtual tables and the shadow tables behind them.

    Read from `sqlite_master` rather than hardcoded, so an entity indexed by a later migration is
    classified correctly without someone remembering to edit a list. These tables are derived: they
    can be deleted and rebuilt from the records at any time, which is why backup excludes them and
    why counting rows in them would report an index as though it were research.
    """
    rows = [
        (str(row["name"]), row["sql"])
        for row in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
    ]
    virtual = {
        name
        for name, definition in rows
        if definition is not None and _FTS5_VIRTUAL_TABLE.match(str(definition)) is not None
    }

    def is_shadow(name: str) -> bool:
        return any(
            name.startswith(f"{indexed}_{suffix}")
            for indexed in virtual
            for suffix in FTS5_SHADOW_SUFFIXES
        )

    return frozenset(name for name, _ in rows if name in virtual or is_shadow(name))


def record_table_names(conn: sqlite3.Connection) -> frozenset[str]:
    """Tables holding research data: every user table except the derived search indexes.

    One definition on purpose. Backup, restore and row counts all need to know what counts as data,
    and three separate answers is how an archive ends up missing a table.
    """
    indexes = search_index_table_names(conn)
    return frozenset(name for name in table_names(conn) if name not in indexes)


def foreign_key_check(conn: sqlite3.Connection) -> tuple[tuple[object, ...], ...]:
    """Rows that violate a foreign key right now; empty means the data matches the schema."""
    return tuple(tuple(row) for row in conn.execute("PRAGMA foreign_key_check"))


# --------------------------------------------------------------------------- snapshots


def utc_stamp() -> str:
    """Compact UTC stamp used in snapshot filenames — sortable, and unambiguous across DST."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def snapshot(conn: sqlite3.Connection, dest_dir: Path, *, name: str | None = None) -> Path:
    """Copy the live database into ``dest_dir`` using SQLite's online backup API.

    The backup API is used rather than copying the file because it stays consistent while other
    connections hold writes — which is exactly when a pre-migration copy has to be taken (SPEC §12).

    Returns:
        The path of the snapshot, so the caller can record where safety lives.
    """
    directory = Path(dest_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (name or f"snapshot-{utc_stamp()}.db")
    if target.exists():
        target.unlink()

    destination = sqlite3.connect(target)
    try:
        conn.backup(destination)
    finally:
        destination.close()
    return target
