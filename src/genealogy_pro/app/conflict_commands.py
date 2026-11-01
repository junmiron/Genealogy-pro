"""`gpro conflicts`: what disagrees, and the sweep that finds it (Task 1.15; SPEC §8).

SPEC §1 requires every capability to be reachable without a browser, so the contradictions screen
has a command-line twin reading the same `load_conflicts` the API and the panel read. The sweep is a
separate verb because filing conflicts is a write: `gpro conflicts` alone never changes the
database, and a researcher who only wants to look is never surprised by rows appearing.

Severity is printed as the word the comparison produced, never a number: SPEC §4 ties it to the
three-valued comparison, and a bare "2" teaches nothing about why two sides cannot both stand.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.conflict_view import (
    ConflictView,
    SweepReport,
    load_conflicts,
    scan_conflicts,
)
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RepositoryError


def _open_or_refuse(db_path: Path) -> sqlite3.Connection | None:
    """Open the database, or say plainly why it cannot be opened, without a traceback."""
    if not db_path.exists():
        print(
            f"gpro conflicts: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro conflicts: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _plural(count: int, singular: str, plural: str) -> str:
    """One conclusion, two conclusions: the counts read as English, not as column names."""
    return singular if count == 1 else plural


def _side_line(side: int, assertion: str, owner: str, sources: tuple[str, ...]) -> str:
    """One alternative with the documents backing it, or the honest absence of any."""
    backing = ", ".join(sources) if sources else "no source cited"
    return f"    side {side}: {assertion} ({owner}: {backing})"


def _print_conflict(conflict: ConflictView) -> None:
    """A conflict as a researcher reads it: subject, field, severity, sides, what settled it."""
    print(f"{conflict.id}  {conflict.subject_label}  {conflict.field_name}  {conflict.severity}")
    print(f"  {conflict.explanation}")
    for side in conflict.sides:
        print(_side_line(side.side, side.assertion, side.owner, side.sources))
    if conflict.resolved:
        print(f"  status: resolved ({conflict.outcome_label})")
        if conflict.preferred_side is not None:
            print(f"  decided in favour of side {conflict.preferred_side}")
    else:
        print("  status: open — this blocks proof (SPEC §5)")


def _print_report(report: SweepReport) -> None:
    """What the sweep read, found, filed, and refused to file twice."""
    print(
        f"swept {report.claims_swept} live "
        f"{_plural(report.claims_swept, 'conclusion', 'conclusions')} "
        f"across {report.statements} field statements"
    )
    print(
        f"  {report.conflicts_found} "
        f"{_plural(report.conflicts_found, 'disagreement', 'disagreements')} found"
    )
    print(f"  {report.filed} {_plural(report.filed, 'conflict', 'conflicts')} filed")
    print(f"  {report.already_on_file} already on file")
    for note in report.notes:
        print(f"  note: {note}")


def handle_conflicts(args: argparse.Namespace) -> int:
    """List the disagreements on file. Reads only: looking never writes."""
    conn = _open_or_refuse(Path(args.db))
    if conn is None:
        return EXIT_FAILURE
    try:
        conflicts = load_conflicts(conn, args.person, include_resolved=args.include_resolved)
    except (RepositoryError, sqlite3.Error) as exc:
        print(f"gpro conflicts: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if not conflicts:
        scope = f"for {args.person}" if args.person else "in this database"
        shown = "any" if args.include_resolved else "open"
        print(f"no {shown} disagreements {scope}.")
        print("Run `gpro conflicts scan` to look for them among live conclusions.")
        return EXIT_OK

    for conflict in conflicts:
        _print_conflict(conflict)
    return EXIT_OK


def handle_conflicts_scan(args: argparse.Namespace) -> int:
    """Sweep live conclusions and file every pair that cannot both be true (SPEC §4, §14 accept 5).

    Deterministic and re-runnable: the same rows produce the same report, and a conflict already on
    file is counted rather than filed a second time.
    """
    conn = _open_or_refuse(Path(args.db))
    if conn is None:
        return EXIT_FAILURE
    try:
        report = scan_conflicts(conn, args.person)
    except (RepositoryError, sqlite3.Error) as exc:
        print(f"gpro conflicts scan: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    _print_report(report)
    return EXIT_OK
