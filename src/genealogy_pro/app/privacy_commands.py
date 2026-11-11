"""`gpro privacy`: who is living, why the tool thinks so, and what may leave the machine.

Task 2.1, AD-13.

Three verbs, three questions:

* `privacy living` — read-only. Prints every person with the verdict and the record behind it.
* `privacy decide <person-id> --yes|--no` — a person's own verdict, written into the row with the
  reason beside it. Once a human decides, the rule is never consulted again (SPEC §6 rule 1).
* `privacy derive` — writes the rule's verdict into the `living` column for people nobody has
  decided about, and records each write in the provenance log so a later reader can see that a
  heuristic, not a person, made the call.
* `privacy export <person-id>` — the GDPR data export: every row the database holds about one
  person.

The split between the first two is the point. An export that inferred living status from today's
  date would be a different file next month (SPEC §12 demands a deterministic export), so the file
  obeys the stored flag and the inference is a separate, reviewable step a researcher runs.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

from genealogy_pro.app import erasure
from genealogy_pro.app.data_export import build_dossier, dossier_csv, dossier_json
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.privacy_view import load_living, tally
from genealogy_pro.domain.enums import ActorKind, TriState
from genealogy_pro.privacy.living import LivingJudgement, render_living_report
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import PersonRepository, RepositoryError


def _open_or_refuse(db_path: Path, verb: str) -> sqlite3.Connection | None:
    """Open the database or print why it cannot be opened. Every privacy verb shares this."""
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


def render_living(judgements: tuple[LivingJudgement, ...], reference_year: int) -> str:
    """The report the terminal prints: a headline, then one line per person."""
    counts = tally(judgements)
    head = (
        f"{len(judgements)} person(s), reference year {reference_year}: "
        f"{counts['living']} flagged living, {counts['not_living']} not living, "
        f"{counts['undecidable']} undecidable"
    )
    return render_living_report(judgements, head)


def handle_privacy_living(args: argparse.Namespace) -> int:
    """Print each person's living verdict and the record behind it. Writes nothing."""
    conn = _open_or_refuse(Path(args.db), "privacy living")
    if conn is None:
        return EXIT_FAILURE
    try:
        judgements = load_living(
            conn, reference_year=args.year, include_retired=args.include_retired
        )
    except sqlite3.Error as exc:
        print(f"gpro privacy living: the read failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if args.json:
        print(
            json.dumps(
                {
                    "reference_year": args.year,
                    "counts": tally(judgements),
                    "people": [
                        {
                            "person_id": judgement.person_id,
                            "label": judgement.label,
                            "stored": judgement.stored.value,
                            "derived": judgement.derived.value,
                            "effective": judgement.effective.value,
                            "reason": judgement.reason,
                            "overridden": judgement.overridden,
                            "redacted_on_export": judgement.redact,
                        }
                        for judgement in judgements
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return EXIT_OK

    print(render_living(judgements, args.year))
    return EXIT_OK


def handle_privacy_decide(args: argparse.Namespace) -> int:
    """Record a human's verdict about whether one person is living.

    `--yes` and `--no` are the only two answers: a decision is the whole point, so there is no
    `--unknown` here. Clearing a decision is not a decision of the same kind — that is what
    `privacy derive` is for, and it only ever writes where no verdict is stored.
    """
    conn = _open_or_refuse(Path(args.db), "privacy decide")
    if conn is None:
        return EXIT_FAILURE
    try:
        people = PersonRepository(conn, ActorKind.USER)
        person = people.get(args.person_id)
        if person is None:
            print(f"gpro privacy decide: no live person {args.person_id}", file=sys.stderr)
            return EXIT_FAILURE
        verdict = TriState.YES if args.yes else TriState.NO
        event = people.update(
            replace(person, living=verdict),
            reason=args.note or f"living status decided by the researcher: {verdict.value}",
        )
        conn.commit()
    except (ValueError, RepositoryError) as exc:
        print(f"gpro privacy decide: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except sqlite3.Error as exc:
        conn.rollback()
        print(f"gpro privacy decide: the write failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if event is None:
        print(f"{args.person_id} already said {verdict.value}; nothing changed")
        return EXIT_OK
    print(f"{args.person_id} is now recorded as {'living' if args.yes else 'not living'}")
    return EXIT_OK


def handle_privacy_derive(args: argparse.Namespace) -> int:
    """Store the rule's verdict for people nobody has decided about.

    A person already flagged `yes` or `no` is left alone: a heuristic does not overrule a decision
    (SPEC §6 rule 1). Only `unknown` rows are written, and each write is a provenance event with the
    reason attached, so the file an export produces later is traceable to this run.
    """
    conn = _open_or_refuse(Path(args.db), "privacy derive")
    if conn is None:
        return EXIT_FAILURE
    try:
        judgements = load_living(
            conn, reference_year=args.year, include_retired=args.include_retired
        )
        to_write = [
            judgement
            for judgement in judgements
            if judgement.stored is TriState.UNKNOWN and judgement.derived is not TriState.UNKNOWN
        ]
        counts = tally(judgements)
        if args.dry_run:
            print(
                f"would write {len(to_write)} living flag(s) of {len(judgements)} people; "
                f"{counts['undecidable']} stay undecidable"
            )
            for judgement in to_write:
                print(f"  {judgement.person_id}  {judgement.label}  ->  {judgement.derived.value}")
            return EXIT_OK

        # A heuristic is not a person: SPEC §12 requires the audit trail to say which.
        people = PersonRepository(conn, ActorKind.SYSTEM)
        written = 0
        for judgement in to_write:
            person = people.get(judgement.person_id)
            if person is None:
                continue
            people.update(
                replace(person, living=judgement.derived),
                reason=f"living status derived: {judgement.reason}",
            )
            written += 1
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        print(f"gpro privacy derive: the write failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(f"derived {written} living flag(s); the rest of the flags are already decided")
    return EXIT_OK


def handle_privacy_erase(args: argparse.Namespace) -> int:
    """Retire a person and everything live that says something about them.

    The dry run is the default posture for a destructive request: the researcher sees the scope
    before the tool writes it, and the write itself is one transaction (SPEC §12).
    """
    conn = _open_or_refuse(Path(args.db), "privacy erase")
    if conn is None:
        return EXIT_FAILURE
    try:
        if args.dry_run:
            scope = erasure.count_for_erasure(conn, args.person_id)
            print(
                f"dry run: erasing {args.person_id} would retire {scope.total} row(s): "
                f"{scope.claims} claim(s), {scope.media_links} media link(s), "
                f"{scope.name_variants} name variant(s), {scope.contradictions} contradiction(s), "
                f"{scope.proposals} queued proposal(s) and the person themself"
            )
            return EXIT_OK

        report = erasure.erase_person(conn, args.person_id, reason=args.reason)
    except (ValueError, RepositoryError) as exc:
        print(f"gpro privacy erase: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except sqlite3.Error as exc:
        print(f"gpro privacy erase: could not write: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    else:
        print(
            f"erased {report.person_id}: {report.total} row(s) retired "
            f"({report.claims} claim(s), {report.media_links} media link(s), "
            f"{report.name_variants} name variant(s), {report.contradictions} contradiction(s), "
            f"{report.proposals} proposal(s), the person themself)"
        )
        print("the rows are still in the database; every live view now refuses them")
        return EXIT_OK
    finally:
        conn.close()


def handle_privacy_export(args: argparse.Namespace) -> int:
    """Write (or print) every record the database holds about one person."""
    conn = _open_or_refuse(Path(args.db), "privacy export")
    if conn is None:
        return EXIT_FAILURE
    try:
        dossier = build_dossier(conn, args.person_id)
    except (ValueError, RepositoryError) as exc:
        print(f"gpro privacy export: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except sqlite3.Error as exc:
        print(f"gpro privacy export: the read failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    text = dossier_json(dossier) if args.format == "json" else dossier_csv(dossier)
    if not args.out:
        print(text)
        return EXIT_OK
    destination = Path(args.out)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"gpro privacy export: cannot write {destination}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"{destination}: {dossier.record_count} record(s) about {args.person_id}")
    return EXIT_OK
