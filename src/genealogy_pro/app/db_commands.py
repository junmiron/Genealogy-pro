"""`gpro db ...` command handlers.

Kept out of `cli.py` so the parser stays a parser: argument definitions here, behaviour there.
The handlers return exit codes rather than raising: a researcher needs one readable line about
their data, not a traceback.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.storage.backup import BackupError, create_backup, restore_backup
from genealogy_pro.storage.engine import EngineError, connect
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


def handle_db_backup(args: argparse.Namespace) -> int:
    """Archive every record table into one timestamped ``.tar.gz`` under ``--out``.

    The archive is verified by the reader (`gpro db restore` checks it before writing anything), so
    this command's job is to say plainly what went in: tables, rows, and the digest that answers "is
    this copy still identical to the one I made?".
    """
    path = Path(str(args.db))
    if not path.exists():
        message = f"gpro db backup: no database at {path}; run `gpro db init` first"
        print(message, file=sys.stderr)
        return EXIT_FAILURE

    try:
        conn = connect(path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro db backup: cannot open {path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    try:
        result = create_backup(conn, Path(str(args.out)))
    except (BackupError, sqlite3.Error, OSError) as exc:
        print(f"gpro db backup: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(f"{result.path}: {result.tables} tables, {result.rows} rows")
    print(f"sha256 {result.sha256}")
    return EXIT_OK


def handle_db_restore(args: argparse.Namespace) -> int:
    """Rebuild an empty database from an archive named by ``--in``.

    The target must be empty: merging two trees is a decision about research, and the refusal
    message already names what was found in the way (SPEC §12 -- ask before changing data, not
    after).

    A restore that left something out says so with the verb that puts it back. The retrieval
    vectors are the one column set this app drops on purpose (bytes, and regenerable from the text
    in the archive), and a researcher who does not know they are gone will read the restored
    database as an archive that lost its meaning half.
    """
    try:
        outcome = restore_backup(Path(str(args.archive)), Path(str(args.db)))
    except (BackupError, MigrationError, EngineError, sqlite3.Error, OSError) as exc:
        print(f"gpro db restore: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(f"{outcome.database}: restored {outcome.rows} rows across {outcome.tables} tables")
    if outcome.skipped_columns:
        print(
            "left out of the archive as derived data: "
            + ", ".join(outcome.skipped_columns)
            + " -- rebuild them with `gpro retrieval index`"
        )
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
