"""`gpro gedcom ...` command handlers.

Inspect is read-only by contract (mapping doc §8): it parses the file and prints what an import
would see -- repair report plus coverage-gap preview -- without touching any database. Import
lands in a later slice of Task 1.5.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.gedcom.gaps import coverage_gaps, render_gap_preview
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import FindingSeverity
from genealogy_pro.gedcom.report import render_repair_report
from genealogy_pro.gedcom.tokenizer import tokenize


def handle_gedcom_inspect(args: argparse.Namespace) -> int:
    """Parse a GEDCOM file and print the repair report plus coverage-gap preview.

    Exit 0 with zero error-severity findings (warnings are printed, not fatal); exit 4 when the
    file cannot be read or any error finding is present -- import would abort or skip records.
    """
    path = Path(str(args.file))
    try:
        data = path.read_bytes()
    except OSError as exc:
        print(f"gpro gedcom inspect: cannot read {path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    parsed = parse(tokenize(data))
    print(render_repair_report(parsed))
    print()
    print(render_gap_preview(coverage_gaps(parsed)))

    errors = sum(1 for f in parsed.findings if f.severity is FindingSeverity.ERROR)
    return EXIT_OK if errors == 0 else EXIT_FAILURE
