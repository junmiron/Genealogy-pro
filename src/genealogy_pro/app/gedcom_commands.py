"""`gpro gedcom ...` command handlers.

Inspect is read-only by contract (mapping doc §8): it parses the file and prints what an import
would see -- repair report plus coverage-gap preview -- without touching any database. Import
writes those drafts in one transaction, or runs the same import and rolls it back for `--dry-run`.
Export goes the other way: it reads the live rows out of the database, writes a GEDCOM 5.5.1 file,
and prints what the format cannot carry (Task 1.16; SPEC §14 acceptance 6).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.export_view import render_export_report, write_export
from genealogy_pro.gedcom.gaps import coverage_gaps, render_gap_preview
from genealogy_pro.gedcom.importer import (
    ImportRequest,
    ProgressStep,
    import_gedcom,
    render_import_summary,
)
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.repair import FindingSeverity
from genealogy_pro.gedcom.report import render_findings, render_repair_report
from genealogy_pro.gedcom.tokenizer import tokenize
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RepositoryError


def _report_progress(step: ProgressStep) -> None:
    """Print one import chunk on stderr, keeping stdout for the report the researcher reads.

    Progress is a status line, not part of the repair report: piping `gpro gedcom import` output to
    a file should capture the report, not the heartbeat.
    """
    print(f"  {step.stage}: {step.done} of {step.total}", file=sys.stderr, flush=True)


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


def handle_gedcom_import(args: argparse.Namespace) -> int:
    """Import a GEDCOM file, or report what a dry run would write without writing it.

    Exit 0 when the run (real or dry) wrote with zero error-severity findings; exit 4 when the
    file or database cannot be read, or the import aborted or skipped a record for an error
    finding -- warnings are printed, not fatal (mapping doc §8).
    """
    path = Path(str(args.file))
    try:
        data = path.read_bytes()
    except OSError as exc:
        print(f"gpro gedcom import: cannot read {path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    db_path = Path(str(args.db))
    if not db_path.exists():
        message = f"gpro gedcom import: no database at {db_path}; run `gpro db init` first"
        print(message, file=sys.stderr)
        return EXIT_FAILURE

    try:
        conn = connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro gedcom import: cannot open {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    try:
        result = import_gedcom(
            conn,
            ImportRequest(data=data, file_name=path.name, dry_run=bool(args.dry_run)),
            progress=_report_progress,
        )
    except (EngineError, sqlite3.Error, RepositoryError) as exc:
        print(f"gpro gedcom import: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(render_import_summary(result))
    findings = render_findings(result.findings)
    if findings:
        print()
        print(findings)
    print()
    print(render_gap_preview(result.gaps))

    return EXIT_OK if not result.aborted and result.errors == 0 else EXIT_FAILURE


def handle_gedcom_export(args: argparse.Namespace) -> int:
    """Write the database out as GEDCOM 5.5.1, reporting everything the format cannot carry.

    Exit 0 when the file was written; exit 4 when the database or the destination cannot be used.
    A dry run builds the document and prints the same report without writing the file or the
    identity keys, so a researcher can see the losses before committing to an export.
    """
    destination = Path(str(args.file))
    db_path = Path(str(args.db))
    if not db_path.exists():
        print(
            f"gpro gedcom export: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return EXIT_FAILURE

    try:
        conn = connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro gedcom export: cannot open {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    try:
        result = write_export(
            conn,
            destination,
            dry_run=bool(args.dry_run),
            redact_living=not bool(args.include_living),
        )
    except (EngineError, sqlite3.Error, RepositoryError, OSError) as exc:
        print(f"gpro gedcom export: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    label = None if args.dry_run else str(destination)
    if args.dry_run:
        print("export dry run: nothing written")
    print(render_export_report(result, label))
    return EXIT_OK
