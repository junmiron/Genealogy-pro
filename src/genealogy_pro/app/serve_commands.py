"""`gpro serve ...` command handlers (Task 1.12; SPEC §8).

One command, one promise: the same database the CLI writes is the database the browser reads. The
server is only started after the app is built, so a bad database path fails before a port is bound
— a half-open workspace that a researcher left running is worse than one that refuses to start.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.main import create_app
from genealogy_pro.storage.engine import EngineError

#: Where the built SPA lives. Absent means the API serves alone, which is a supported state, not
#: a broken one: SPEC §1 requires the tool to work with no UI at all.
DEFAULT_WEB_DIR: Path = Path("web/dist")


def build_server_app(db_path: Path, web_dir: Path | None) -> FastAPI:
    """Build the ASGI app, attaching the SPA only when it has actually been built."""
    app = create_app(db_path, web_dir=web_dir)
    app.state.workspace_dir = Path("data/trees")
    return app


def handle_serve(
    args: argparse.Namespace,
    run: Callable[..., None] | None = None,
) -> int:
    """Start the workspace on loopback.

    Exit 0 when the server ran (in tests, when it was *about* to run with a sound app); exit 4
    when the database cannot be opened or migrated. Nothing here chooses a port other than the
    one asked for: the default is loopback-only by design, so a shared machine never turns a
    family tree into a public endpoint.
    """
    db_path = Path(str(args.db))
    web_dir = Path(str(getattr(args, "web_dir", DEFAULT_WEB_DIR)))

    try:
        app = build_server_app(db_path, web_dir)
    except (EngineError, OSError, sqlite3.Error) as exc:
        print(f"gpro serve: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    if not web_dir.is_dir():
        print(
            f"note: no built interface at {web_dir}; the API is served alone. "
            "`npm run build` in web/ adds the workspace on the same port.",
            file=sys.stderr,
        )

    host = str(args.host)
    port = int(args.port)
    print(f"Genealogy Pro workspace: http://{host}:{port}  (database {db_path})")

    server = run or _run_uvicorn
    try:
        server(app, host=host, port=port, reload=bool(args.reload))
    except KeyboardInterrupt:
        print("\nworkspace stopped")
    return EXIT_OK


def _run_uvicorn(app: FastAPI, *, host: str, port: int, reload: bool) -> None:
    """The real server, kept separate so a test can substitute it without touching uvicorn."""
    uvicorn.run(app, host=host, port=port, reload=reload)
