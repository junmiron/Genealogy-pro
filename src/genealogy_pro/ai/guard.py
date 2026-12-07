"""The only database connection the AI layer is allowed to open: a read-only one.

SPEC §6 rule 1 says the AI layer cannot write conclusions, enforced by a guard plus a test
that attempts the forbidden writes and expects rejection. A SQLite read-only URI is that
guard: rejection happens inside the database engine, so it does not depend on every future
caller remembering to be polite. Writing anything — a proposal, a note, a row anywhere —
requires a connection this package cannot produce.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Final
from urllib.parse import quote

_URI_SCHEME: Final[str] = "file:"


def open_read_only(path: str | Path) -> sqlite3.Connection:
    """Open an existing database for reading only. Writes fail inside SQLite.

    A missing file is an error, not a fresh empty database: ``mode=ro`` will not invent a
    database, which is also why a typo in a path cannot silently "work" against nothing.
    """
    uri = (
        f"{_URI_SCHEME}{quote(str(Path(path).resolve()).replace(chr(92), '/'), safe='/:')}?mode=ro"
    )
    conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    conn.row_factory = sqlite3.Row
    #: SQLite reads the header lazily, so connecting to a text file "succeeds" and the failure
    #: surfaces three calls later, inside a query nobody expected to raise. The probe makes the
    #: guard answer at open time, where the caller can name the bad path (SPEC 11 contract row).
    conn.execute("PRAGMA schema_version")
    return conn
