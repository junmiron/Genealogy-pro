"""`gpro capture ...` command handlers (Task 1.7).

Capture is the researcher speaking without a file in between: a scan joining the media
library, a fact typed by hand. Like the GEDCOM commands the contract is one readable line
on success and exit 4 on refusal — a half-written research record is always a refusal, never
a warning.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.capture.evidence import EvidenceOptions, add_evidence
from genealogy_pro.capture.media import CaptureError, CaptureOptions, add_file
from genealogy_pro.domain.enums import ClaimType, EvidenceType, SourceTier
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RecordNotFoundError, RepositoryError


def handle_capture_media(args: argparse.Namespace) -> int:
    """Store a file in the media library by content address and record it.

    Exit 0 when the object (new or already present) stands in library and database together;
    exit 4 when the file, the database or a named owner is not there. A failed link leaves the
    media object written — the bytes are safe and the link is one retry away, which loses
    less than rolling the stored scan back.
    """
    db_path = Path(str(args.db))
    if not db_path.exists():
        print(
            f"gpro capture media: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return EXIT_FAILURE

    try:
        conn = connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro capture media: cannot open {db_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    try:
        try:
            added = add_file(
                conn,
                str(args.file),
                str(args.library),
                CaptureOptions(
                    url=args.url,
                    mime=args.mime,
                    person_id=args.person,
                    claim_id=args.claim,
                    role=str(args.role),
                ),
            )
        except (CaptureError, RecordNotFoundError, RepositoryError) as exc:
            print(f"gpro capture media: {exc}", file=sys.stderr)
            return EXIT_FAILURE
    finally:
        conn.close()

    what = "added" if added.created else "already in the library"
    line = (
        f"capture media: {Path(str(args.file)).name} → {added.media_id} {what} "
        f"({added.mime_type}, sha256 {added.sha256[:12]}…)"
    )
    if added.link_id is not None:
        owner = f"person {args.person}" if args.person is not None else f"claim {args.claim}"
        line += f"; linked to {owner} as {args.role}"
    elif args.person is not None or args.claim is not None:
        line += "; link already existed"
    print(line)
    return EXIT_OK


def _open_or_refuse(db_path: Path, command: str) -> sqlite3.Connection | None:
    """Open the research database or print the refusal — same message for both capture commands."""
    if not db_path.exists():
        print(
            f"gpro {command}: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro {command}: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def handle_capture_evidence(args: argparse.Namespace) -> int:
    """Type a fact from a record into provider, source, extract and conclusion.

    Exit 0 when the conclusion stands citing its extract (status HYPOTHESIS — every manual
    fact awaits review); exit 4 when the database, the person or the shape is wrong. The
    four rows commit together: a conclusion that lost its citation halfway is the orphan the
    whole schema exists to forbid.
    """
    db_path = Path(str(args.db))
    conn = _open_or_refuse(db_path, "capture evidence")
    if conn is None:
        return EXIT_FAILURE

    try:
        try:
            captured = add_evidence(
                conn,
                EvidenceOptions(
                    person_id=str(args.person),
                    claim_type=ClaimType(str(args.type)),
                    extracted_text=str(args.extract),
                    citation=str(args.citation),
                    title=str(args.title),
                    value=args.value,
                    date=args.date,
                    url=args.url,
                    tier=SourceTier(int(args.tier)),
                    evidence_type=None
                    if args.evidence_type is None
                    else EvidenceType(str(args.evidence_type)),
                    created_or_published=args.created,
                    language=args.language,
                ),
            )
        except (CaptureError, RecordNotFoundError, RepositoryError) as exc:
            print(f"gpro capture evidence: {exc}", file=sys.stderr)
            return EXIT_FAILURE
    finally:
        conn.close()

    again = " (citing the same source again)" if captured.reused_source else ""
    print(
        f"capture evidence: {captured.claim_id} {args.type} for {args.person} "
        f"from {captured.source_id} citing {captured.evidence_id}{again}; "
        "HYPOTHESIS — awaiting review"
    )
    return EXIT_OK
