"""`gpro coverage`: the dashboard headline from a terminal (Task 1.17; SPEC §1, §14 acceptance 1a).

SPEC §14 acceptance 1a says an unsourced import must show a coverage-gap report rather than an empty
app, and SPEC §1 says every capability is reachable without a browser. The report itself is
:func:`genealogy_pro.app.coverage_view.load_coverage` — the same call the API route and the web
panel use — so the terminal, the JSON and the screen can never disagree about who is unsourced.

Read-only: this command never writes, never scores, and never decides anything. It answers one
question — what is missing — and the canned next step beside each gap is a starting point, not a
conclusion (ADR-010: advice is not adjudication).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.coverage_view import load_coverage
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.evidence.coverage import CoverageReport, render_report
from genealogy_pro.storage.engine import EngineError, connect

#: A terminal is not a dashboard: the list is capped so the headline stays readable. `--limit 0`
#: means print every gap.
DEFAULT_GAP_LIMIT: int = 20


def _open_or_refuse(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        print(
            "gpro coverage: no database at "
            f"{db_path}; run `gpro db init` and `gpro gedcom import` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro coverage: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _as_json(report: CoverageReport, limit: int | None) -> str:
    """The same numbers the panel renders, so a script and a screen read one report.

    `limit` bounds the list but not the counts above it: a caller who asks for the top 20 gaps still
    gets the true number of people with gaps, otherwise the JSON answers a different question than
    the prose.
    """
    shown = report.gaps if limit is None else report.gaps[:limit]
    return json.dumps(
        {
            "headline": report.headline,
            "total_people": report.total_people,
            "people_with_any_source": report.people_with_any_source,
            "people_with_authority_source": report.people_with_authority_source,
            "unsourced_people": report.unsourced_people,
            "people_with_gaps": len(report.gaps),
            "gaps": [
                {
                    "person_id": gap.person_id,
                    "label": gap.label,
                    "gaps": list(gap.gaps),
                    "advice": list(gap.advice),
                }
                for gap in shown
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


def handle_coverage(args: argparse.Namespace) -> int:
    """Print source coverage first, then the ranked gaps (or the same report as JSON)."""
    conn = _open_or_refuse(Path(args.db))
    if conn is None:
        return EXIT_FAILURE
    try:
        report = load_coverage(conn)
    except sqlite3.Error as exc:
        print(f"gpro coverage: the read failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if args.json:
        print(_as_json(report, None if args.limit == 0 else args.limit))
        return EXIT_OK

    print(render_report(report, limit=None if args.limit == 0 else args.limit))
    return EXIT_OK
