"""`gpro chain <claim-id>`: one conclusion's whole reasoning path, without a browser (Task 1.14).

SPEC §1 makes every capability reachable from the command line, and SPEC §5 requires the verdict and
the failed conditions to be stated -- never a percentage. So the output prints points against the
policy's own budget ("30 of 30 points"), names every leg the chain does not have (ADR-020), and
reports a broken audit trail rather than presenting a partial one as the whole story.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.domain.scoring import round_half_up
from genealogy_pro.evidence.chain import ProvenanceChain, claim_word
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import RepositoryError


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


def _count(count: int, singular: str, plural: str) -> str:
    """One extract, two extracts: the counts read as English, not as column names."""
    return singular if count == 1 else plural


def _stated(value: str | None) -> str:
    """A field that may be empty is named as empty, never left blank (SPEC §4)."""
    return value if value else "not stated"


def _day(value: object) -> str:
    """A stored timestamp as a day: the chain says when, not down to the second."""
    return "not recorded" if value is None else str(value)[:10]


def _print_verdict(chain: ProvenanceChain) -> None:
    subject = chain.subject_label or chain.subject_person_id
    print(f"conclusion {chain.claim_id}")
    print(f"  asserts: {claim_word(chain.claim_type)} of {subject}")
    print(f"  status: {chain.status.value.lower()}")
    print(f"  verdict: {chain.verdict}")
    if chain.failed_conditions:
        print("  gate conditions that failed (SPEC §5):")
        for condition in chain.failed_conditions:
            print(f"    - {condition}")
    else:
        print("  gate: every SPEC §5 condition passes")
    if chain.integrity:
        print("  audit trail: BROKEN")
        for problem in chain.integrity:
            print(f"    - {problem}")
    else:
        print("  audit trail: every entry links to the one before it")


def _print_witnesses(chain: ProvenanceChain) -> None:
    extracts = len(chain.witnesses)
    sources = chain.source_count()
    if extracts == 0:
        print("\nwitnesses: none quoted")
        return
    print(
        f"\nwitnesses: {extracts} {_count(extracts, 'extract', 'extracts')}"
        f" from {sources} {_count(sources, 'source', 'sources')}"
    )
    for index, witness in enumerate(chain.witnesses, start=1):
        confidence = "not stated" if witness.confidence is None else str(witness.confidence)
        print(
            f'  {index}. "{witness.extracted_text}" ({witness.evidence_type.value}, {confidence})'
        )
        print(f"     source: {witness.source_title} [{witness.tier.name.lower()}]")
        print(f"     citation: {witness.citation}")
        print(f"     provider: {witness.provider_name} ({witness.provider_kind.value})")
        print(f"     repository: {_stated(witness.repository_reference)}")
        print(
            f"     record date: {_stated(witness.record_date)}; seen {_day(witness.retrieved_at)}"
        )
        print(f"     root original(s): {', '.join(chain.original_labels(witness))}")
        if witness.quality is not None:
            print(f"     citation quality asserted: {witness.quality}")
        if witness.analysis_note:
            print(f"     note: {witness.analysis_note}")


def _print_media(chain: ProvenanceChain) -> None:
    if not chain.media:
        return
    print(f"\nmedia: {len(chain.media)} object(s)")
    for item in chain.media:
        where = "local file" if item.is_local else "remote address"
        digest = "bytes not fetched yet" if item.sha256 is None else f"sha256 {item.sha256[:12]}"
        print(f"  {item.media_id} ({item.role}) -- {item.locator} [{item.mime_type}, {where}]")
        print(f"     captured: {_day(item.captured_at)}; {digest}")
        if item.segments:
            for position, segment in enumerate(item.segments, start=1):
                print(f'     transcription {position} ({segment.confidence}): "{segment.text}"')
        else:
            print("     transcription: none recorded")


def _print_conflicts(chain: ProvenanceChain) -> None:
    if not chain.conflicts:
        print("\nconflicts: none recorded (SPEC §4: nothing was decided against)")
        return
    print(f"\nconflicts: {len(chain.conflicts)}")
    for conflict in chain.conflicts:
        state = "settled" if conflict.resolution is not None else "open"
        outcome = "" if conflict.resolution is None else f" ({conflict.resolution.outcome.value})"
        print(
            f"  {conflict.id} -- {conflict.severity.value}, {state}{outcome}"
            f" on field {conflict.field_name}"
        )
        print(f"     {conflict.explanation}")
        for side in conflict.sides:
            owner = (
                f"extract {side.evidence_id}"
                if side.evidence_id
                else f"conclusion {side.claim_id}"
                if side.claim_id
                else "no record cited"
            )
            print(f'     side {side.side}: "{side.assertion}" ({owner})')


def _print_calculation(chain: ProvenanceChain) -> None:
    if not chain.calculation:
        print("\ncalculation: no components stored, so the total has no parts to show")
        return
    pack = (
        "pack version unknown" if chain.policy_version is None else f"pack v{chain.policy_version}"
    )
    total = "unscored" if chain.score is None else f"{chain.score} of 100 points"
    print(f"\ncalculation: {total} ({pack})")
    for component in chain.calculation:
        points = round_half_up(component.value * component.weight)
        name = component.component.value.replace("_", " ")
        print(f"  {name}: {points} of {component.weight} points")


def _print_trail(chain: ProvenanceChain) -> None:
    if not chain.trail:
        print("\nreasoning path: no audit entries recorded")
        return
    print(f"\nreasoning path: {len(chain.trail)} entries, oldest first")
    for event in chain.trail:
        reason = event.reason if event.reason else "no reason recorded"
        print(f"  {_day(event.at)} {event.action.value} by {event.actor_kind.value}: {reason}")


def _print_gaps(chain: ProvenanceChain) -> None:
    if not chain.gaps:
        print("\nlegs missing: none -- every link of SPEC §1 story 5 is present")
        return
    print("\nlegs the chain does not have:")
    for gap in chain.gaps:
        print(f"  - {gap}")


def handle_chain(args: argparse.Namespace) -> int:
    """Print one conclusion's chain: verdict, witnesses, media, conflicts, arithmetic, trail.

    The verdict leads because SPEC §5 wants the answer with the reasons beside it, and the
    arithmetic is printed as points against the pack's own budget, never as a percentage.
    """
    conn = _open_or_refuse(Path(args.db), "chain")
    if conn is None:
        return EXIT_FAILURE
    try:
        chain = load_chain(conn, args.claim)
    except (RepositoryError, sqlite3.Error) as exc:
        print(f"gpro chain: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if chain is None:
        print(f"gpro chain: no live conclusion {args.claim}", file=sys.stderr)
        return EXIT_FAILURE

    _print_verdict(chain)
    _print_witnesses(chain)
    _print_media(chain)
    _print_conflicts(chain)
    _print_calculation(chain)
    _print_trail(chain)
    _print_gaps(chain)
    return EXIT_OK
