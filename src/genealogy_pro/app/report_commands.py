"""`gpro report`: a research report written to a printable HTML file (Task 2.2, SPEC §1 story 6).

Two verbs, matching the two questions a report answers:

* `report person <person-id>` — everything one page says about one person.
* `report argument <claim-id>` — one conclusion's chain, laid out as a proof argument.

The output is HTML with print CSS, not a PDF. A browser's Print command makes the PDF, which keeps
the renderer single: the page a researcher sees on screen is the page that comes out of the printer,
and a second renderer (a PDF library) would be a second opinion about the same conclusion — the
exact failure ADR-019 exists to prevent.

Living people are redacted here exactly as they are in an export (AD-13), and the report says on the
page that it did so. Nothing in this module computes a score: the numbers it prints are the counts
and bands `evidence.chain` and `evidence.coverage` already produced.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.report_view import build_person_report, build_proof_report
from genealogy_pro.reports.document import ReportDocument
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RecordNotFoundError


def _open_or_refuse(db_path: Path, verb: str) -> sqlite3.Connection | None:
    """Open the database or print why it cannot be opened."""
    if not db_path.exists():
        print(
            f"gpro {verb}: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro {verb}: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _write_report(document: ReportDocument, out: Path | None) -> int:
    """Write the page, or print it, and say where it went.

    Without `--out` the HTML goes to the terminal, which is what a shell user piping into `grep`
    or a temp file wants. With `--out` the file is the deliverable and the terminal gets one line
    naming it, so a printed report always has a name attached to it.
    """
    page = document.to_html()
    if out is None:
        print(page)
        return EXIT_OK
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    except OSError as exc:
        print(f"gpro report: cannot write {out}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"wrote {out} ({len(page)} characters) — open it in a browser and Print for the PDF")
    return EXIT_OK


def handle_report_person(args: argparse.Namespace) -> int:
    """`gpro report person <person-id> [--out report.html] [--year 2026]`."""
    conn = _open_or_refuse(Path(args.db), "report person")
    if conn is None:
        return EXIT_FAILURE
    try:
        document = build_person_report(conn, args.person_id, reference_year=args.year)
    except (RecordNotFoundError, ValueError) as exc:
        print(f"gpro report person: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    return _write_report(document, Path(args.out) if args.out else None)


def handle_report_argument(args: argparse.Namespace) -> int:
    """`gpro report argument <claim-id> [--out argument.html]`."""
    conn = _open_or_refuse(Path(args.db), "report argument")
    if conn is None:
        return EXIT_FAILURE
    try:
        document = build_proof_report(conn, args.claim_id)
    except (RecordNotFoundError, ValueError) as exc:
        print(f"gpro report argument: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    return _write_report(document, Path(args.out) if args.out else None)
