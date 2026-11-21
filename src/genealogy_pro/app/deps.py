"""Per-request database access (Task 1.12).

One connection per request, always closed. The path comes from `app.state.db_path`, which
:func:`genealogy_pro.api.main.create_app` sets: a dependency factory that closes over the path
would work too, but keeping the file on the app object means the health route, the error handlers
and the routers all read the same value, and a test that builds a second app over a tmp database
cannot accidentally borrow the first one's.

The connection comes from :func:`genealogy_pro.storage.engine.connect`, so every request inherits
the same WAL, foreign-key and synchronous pragmas the CLI uses: the API is not a second, looser
door into the same file.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request

from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.workspace import WorkspaceCatalog


def resolve_current_db_path(request: Request) -> Path:
    """Resolve the active database path dynamically from the workspace catalog if enabled."""
    ws_dir = getattr(request.app.state, "workspace_dir", None)
    if ws_dir is not None:
        try:
            ws_path = Path(ws_dir)
            if (ws_path / "workspace.json").exists():
                catalog = WorkspaceCatalog(ws_path)
                active_tree = catalog.get_active_tree()
                target = Path(active_tree.db_path)
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    init_database(target)
                request.app.state.db_path = target
                return target
        except Exception:
            pass

    target = Path(getattr(request.app.state, "db_path", Path("data/genealogy.db")))
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        init_database(target)
    return target


def get_connection(request: Request) -> Iterator[sqlite3.Connection]:
    """Yield a connection to the request's own database, then close it.

    ``same_thread=False`` is not a loosening of the integrity rules; it is the price of FastAPI's
    thread pool. A sync route's dependency is resolved by one worker and the route body runs on
    another, so a connection that refuses to cross that boundary answers every concurrent request
    with a 500 -- which is exactly what the dashboard did before this line existed. The connection
    still belongs to one request, is never shared between requests, and SQLite serialises its use.
    """
    db_path = resolve_current_db_path(request)
    conn = connect(db_path, same_thread=False)
    try:
        yield conn
    finally:
        conn.close()
