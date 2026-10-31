"""`gpro review ...` command handlers (Task 1.12).

The queue is the human half of SPEC §6 rule 1. A machine can put a suggestion in; only a person
can take it out, and the two exits are not symmetric: accepting writes evidence plus a draft claim,
rejecting writes a reason and nothing else. Exit 0 on a decision, exit 4 when the id is gone, the
note is empty or the suggestion has already been decided.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.entities import utcnow
from genealogy_pro.review.queue import (
    Correction,
    QueueEntry,
    ReviewError,
    accept,
    queue,
    reject,
)
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RecordNotFoundError, RepositoryError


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


def _reading(confidence: int | None) -> str:
    """How sure the model was, in words — never as a bare percentage.

    SPEC §4 ties confidence bands to the proof gate, and the gate has not run yet: an undecided
    suggestion printed as "93%" reads like a claim that is 93% true. The web queue words it the same
    way for the same reason, so the CLI does too.
    """
    if confidence is None:
        return "no confidence reported"
    if confidence >= 95:
        return "very sure of the reading"
    if confidence >= 80:
        return "fairly sure of the reading"
    if confidence >= 70:
        return "unsure of the reading"
    return "barely legible reading"


def _render(entry: QueueEntry) -> str:
    proposal = entry.proposal
    when = proposal.created_at.strftime("%Y-%m-%d %H:%M")
    page = "" if proposal.page_number is None else f" p{proposal.page_number}"
    date = proposal.event_date or "no date"
    value = proposal.value or "no value"
    return (
        f"{proposal.id}  {entry.person_label}  {proposal.claim_type}: "
        f"{value} ({date})\n"
        f"    source: {entry.citation}{page}  model {proposal.model_id}  "
        f"model {_reading(proposal.confidence)}  {when}\n"
        f'    "{proposal.extracted_text}"'
    )


def handle_review_queue(args: argparse.Namespace) -> int:
    """List the suggestions still waiting for a decision."""
    conn = _open_or_refuse(Path(str(args.db)), "review queue")
    if conn is None:
        return EXIT_FAILURE
    try:
        entries = queue(conn, person_id=args.person)
    except (ReviewError, RepositoryError, sqlite3.Error) as exc:
        print(f"gpro review queue: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if not entries:
        scope = f" for {args.person}" if args.person else ""
        print(f"review queue: nothing pending{scope}.")
        return EXIT_OK

    print(f"review queue: {len(entries)} pending suggestion(s)")
    for entry in entries:
        print(_render(entry))
    return EXIT_OK


def handle_review_accept(args: argparse.Namespace) -> int:
    """Accept one suggestion: it becomes evidence and a draft claim, in one transaction."""
    conn = _open_or_refuse(Path(str(args.db)), "review accept")
    if conn is None:
        return EXIT_FAILURE
    try:
        decision = accept(
            conn,
            args.id,
            note=args.note,
            correction=Correction(value=args.value, event_date=args.date),
            at=utcnow(),
        )
    except (RecordNotFoundError, RepositoryError, ReviewError, sqlite3.Error) as exc:
        print(f"gpro review accept: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(
        f"accepted {decision.proposal_id}: evidence {decision.evidence_id} and draft claim "
        f"{decision.claim_id} created; the claim is a hypothesis until the gate proves it"
    )
    return EXIT_OK


def handle_review_reject(args: argparse.Namespace) -> int:
    """Reject one suggestion. Nothing is written except the decision and its reason."""
    conn = _open_or_refuse(Path(str(args.db)), "review reject")
    if conn is None:
        return EXIT_FAILURE
    try:
        decision = reject(conn, args.id, note=args.note, at=utcnow())
    except (RecordNotFoundError, RepositoryError, ReviewError, sqlite3.Error) as exc:
        print(f"gpro review reject: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(f"rejected {decision.proposal_id}: {decision.note}")
    return EXIT_OK
