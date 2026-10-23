"""`gpro db ...` command handlers.

Kept out of `cli.py` so the parser stays a parser: argument definitions here, behaviour there. The
handlers return exit codes rather than raising: a researcher needs one readable line about their
data, not a traceback.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.storage.engine import EngineError
from genealogy_pro.storage.migrator import MigrationError, MigrationReport, init_database


def handle_db_init(args: argparse.Namespace) -> int:
    """Create the database if it does not exist and apply any pending migrations.

    Safe to re-run: an up-to-date database is reported as such and left untouched. A copy is taken
    into `<db-dir>/backups/` before an existing database changes shape (SPEC §12).
    """
    path = Path(str(args.db))
    try:
        report = init_database(path, backup_dir=path.parent / "backups")
    except (MigrationError, EngineError, sqlite3.Error) as exc:
        # MigrationIntegrityError arrives here too: edited history must stop the run, not warn.
        print(f"gpro db init: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(describe_init(path, report))
    return EXIT_OK


def describe_init(path: Path, report: MigrationReport) -> str:
    """One line saying what happened to this specific file — including when nothing did."""
    if report.up_to_date:
        return f"{path}: schema already current (version {report.to_version})"

    names = ", ".join(f"{item.version:04d}_{item.name}" for item in report.applied)
    line = f"{path}: migrated {report.from_version} -> {report.to_version} ({names})"
    if report.snapshot_path is not None:
        line += f"; pre-migration copy at {report.snapshot_path}"
    return line
