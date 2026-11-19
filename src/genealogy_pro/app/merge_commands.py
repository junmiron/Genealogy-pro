"""`gpro merge ...` handlers for the M3 human identity review queue."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.identity.candidate import (
    CandidateBelowThresholdError,
    CandidateNotFoundError,
    CandidateNotPendingError,
    IdentitySuggestion,
)
from genealogy_pro.identity.queue import MergeCandidateRepository
from genealogy_pro.identity.score import classify
from genealogy_pro.storage.engine import EngineError, connect


def _open_or_refuse(db_path: Path, command: str) -> sqlite3.Connection | None:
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


def handle_merge_queue(args: argparse.Namespace) -> int:
    """List pending identity candidates, with the evidence and band that produced each score."""
    conn = _open_or_refuse(Path(str(args.db)), "merge queue")
    if conn is None:
        return EXIT_FAILURE
    try:
        entries = MergeCandidateRepository(conn).pending(person_id=args.person)
    except (sqlite3.Error, ValueError) as exc:
        print(f"gpro merge queue: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if not entries:
        scope = f" for {args.person}" if args.person else ""
        print(f"merge queue: nothing pending{scope}.")
        return EXIT_OK
    print(f"merge queue: {len(entries)} pending candidate(s)")
    for candidate in entries:
        print(
            f"{candidate.id}  {candidate.person_a_id} <-> {candidate.person_b_id}  "
            f"{classify(candidate.score)} ({candidate.score})\n"
            f"    {candidate.provider_id} / {candidate.source_reference}\n"
            f"    signals: {candidate.signals}"
        )
    print("    A human decision records a match; it never automatically merges Person rows.")
    return EXIT_OK


def _signals_from_json(raw: str) -> dict[str, float]:
    """Parse and validate the researcher-supplied signal map."""
    signals = json.loads(raw)
    if not isinstance(signals, dict) or not all(
        isinstance(key, str) and isinstance(value, (int, float)) for key, value in signals.items()
    ):
        raise ValueError("--signals must be a JSON object of signal name to numeric strength")
    return {key: float(value) for key, value in signals.items()}


def handle_merge_suggest(args: argparse.Namespace) -> int:
    """Create a source-backed candidate from researcher-recorded comparison signals."""
    conn = _open_or_refuse(Path(str(args.db)), "merge suggest")
    if conn is None:
        return EXIT_FAILURE
    try:
        signals = _signals_from_json(args.signals)
        candidate = MergeCandidateRepository(conn).enqueue(
            IdentitySuggestion(
                person_a_id=args.person_a,
                person_b_id=args.person_b,
                provider_id=args.provider,
                source_reference=args.reference,
                signals=signals,
                reason=args.note,
            )
        )
    except (CandidateBelowThresholdError, ValueError, sqlite3.Error) as exc:
        print(f"gpro merge suggest: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    print(
        f"queued {candidate.id}: score {candidate.score} ({classify(candidate.score)}); "
        "awaiting a human decision"
    )
    return EXIT_OK


def handle_merge_accept(args: argparse.Namespace) -> int:
    """Confirm an identity candidate. This records a decision, not a physical person merge."""
    conn = _open_or_refuse(Path(str(args.db)), "merge accept")
    if conn is None:
        return EXIT_FAILURE
    try:
        candidate = MergeCandidateRepository(conn).confirm(args.id, note=args.note)
    except (CandidateNotFoundError, CandidateNotPendingError, ValueError, sqlite3.Error) as exc:
        print(f"gpro merge accept: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    print(f"confirmed {candidate.id}: review decision recorded; no Person rows were merged")
    return EXIT_OK


def handle_merge_reject(args: argparse.Namespace) -> int:
    """Reject an identity candidate; both people remain distinct."""
    conn = _open_or_refuse(Path(str(args.db)), "merge reject")
    if conn is None:
        return EXIT_FAILURE
    try:
        candidate = MergeCandidateRepository(conn).reject(args.id, note=args.note)
    except (CandidateNotFoundError, CandidateNotPendingError, ValueError, sqlite3.Error) as exc:
        print(f"gpro merge reject: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    print(f"rejected {candidate.id}: both people remain distinct ({args.note})")
    return EXIT_OK
