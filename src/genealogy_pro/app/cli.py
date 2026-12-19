"""The `gpro` command-line entry point.

Stdlib ``argparse`` on purpose: M0 keeps zero runtime dependencies so the deterministic core stays
byte-reproducible (SPEC §3 AD-5). Later milestones add subcommands here rather than introducing a
second entry point, and the FastAPI app shell is launched by ``gpro serve``.

Exit codes
----------
``0``  success (also returned for bare ``gpro``, which prints help as information)
``2``  usage error — unknown command or malformed arguments
``3``  command is specified but not implemented yet, with the task that will implement it
``4``  the command ran and failed — bad data, a refused migration, an unreadable file
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import date
from typing import Final

from genealogy_pro import __version__
from genealogy_pro.ai.backends import ENV_BACKEND
from genealogy_pro.ai.lmstudio import DEFAULT_BASE_URL, ENV_BASE_URL
from genealogy_pro.app.ai_commands import handle_ai_preflight
from genealogy_pro.app.archive_commands import (
    handle_archive_fetch,
    handle_archive_providers,
    handle_archive_search,
)
from genealogy_pro.app.capture_commands import (
    handle_capture_evidence,
    handle_capture_media,
)
from genealogy_pro.app.chain_commands import handle_chain
from genealogy_pro.app.conflict_commands import (
    handle_conflicts,
    handle_conflicts_scan,
)
from genealogy_pro.app.coverage_commands import DEFAULT_GAP_LIMIT, handle_coverage
from genealogy_pro.app.db_commands import handle_db_backup, handle_db_init, handle_db_restore
from genealogy_pro.app.desktop import handle_desktop
from genealogy_pro.app.draft_commands import DEFAULT_DRAFT_TIMEOUT, handle_ai_draft
from genealogy_pro.app.exit_codes import (
    EXIT_FAILURE,
    EXIT_NOT_IMPLEMENTED,
    EXIT_OK,
    EXIT_USAGE_ERROR,
)
from genealogy_pro.app.gedcom_commands import (
    handle_gedcom_export,
    handle_gedcom_import,
    handle_gedcom_inspect,
)
from genealogy_pro.app.merge_commands import (
    handle_merge_accept,
    handle_merge_queue,
    handle_merge_reject,
    handle_merge_suggest,
)
from genealogy_pro.app.pack_commands import (
    handle_pack_clear,
    handle_pack_list,
    handle_pack_set,
    handle_pack_show,
)
from genealogy_pro.app.privacy_commands import (
    handle_privacy_decide,
    handle_privacy_derive,
    handle_privacy_erase,
    handle_privacy_export,
    handle_privacy_living,
)
from genealogy_pro.app.report_commands import (
    handle_report_argument,
    handle_report_person,
)
from genealogy_pro.app.research_commands import handle_research_plan
from genealogy_pro.app.retrieval_commands import (
    handle_retrieval_index,
    handle_retrieval_query,
)
from genealogy_pro.app.review_commands import (
    handle_review_accept,
    handle_review_queue,
    handle_review_reject,
)
from genealogy_pro.app.serve_commands import DEFAULT_WEB_DIR, handle_serve
from genealogy_pro.app.transcribe_commands import (
    DEFAULT_MEDIA_LIBRARY,
    DEFAULT_RECORD_TYPE,
    handle_ai_transcribe,
)
from genealogy_pro.app.tree_commands import handle_person, handle_tree
from genealogy_pro.capture.evidence import DEFAULT_EVIDENCE_TYPE, DEFAULT_TIER
from genealogy_pro.capture.media import DEFAULT_LIBRARY
from genealogy_pro.domain.enums import EvidenceType
from genealogy_pro.evidence.tree_view import DEFAULT_TREE_GENERATIONS, MAX_TREE_GENERATIONS

#: Exit codes live in `exit_codes` (handlers need them without importing this module back); they are
#: re-exported here because the CLI is what a caller or test reaches for when asking how it failed.
__all__ = ["EXIT_FAILURE", "EXIT_NOT_IMPLEMENTED", "EXIT_OK", "EXIT_USAGE_ERROR"]

DEFAULT_DB_PATH: Final[str] = "data/genealogy.db"
#: The server ROOT, not ``/v1``: preflight reads the native catalog beside ``/v1``, so a root with
#: ``/v1`` baked in would probe ``/v1/v1/models``. lmstudio owns the canonical value.
DEFAULT_LMSTUDIO_BASE_URL: Final[str] = DEFAULT_BASE_URL
LMSTUDIO_BASE_URL_ENV: Final[str] = ENV_BASE_URL
#: Which server the app talks to when nobody says otherwise. `backends` owns the name; this is the
#: line a user reads in `--help`.
AI_BACKEND_ENV: Final[str] = ENV_BACKEND

#: A command path is the full argv prefix identifying an operation, e.g. ``("db", "init")``.
type CommandPath = tuple[str, ...]

Handler = Callable[[argparse.Namespace], int]

#: Every operation the specification promises. The invariant test asserts each one is either
#: implemented or a declared stub — no command may dispatch to nothing.
COMMAND_PATHS: Final[frozenset[CommandPath]] = frozenset(
    {
        ("db", "init"),
        ("db", "backup"),
        ("db", "restore"),
        ("ai", "preflight"),
        ("ai", "transcribe"),
        ("ai", "draft"),
        ("capture", "media"),
        ("capture", "evidence"),
        ("gedcom", "inspect"),
        ("gedcom", "import"),
        ("gedcom", "export"),
        ("review", "queue"),
        ("review", "accept"),
        ("review", "reject"),
        ("archive", "providers"),
        ("archive", "search"),
        ("archive", "fetch"),
        ("merge", "queue"),
        ("merge", "suggest"),
        ("merge", "accept"),
        ("merge", "reject"),
        ("tree",),
        ("person",),
        ("chain",),
        ("conflicts",),
        ("conflicts", "scan"),
        ("coverage",),
        ("privacy", "living"),
        ("privacy", "decide"),
        ("privacy", "derive"),
        ("privacy", "erase"),
        ("privacy", "export"),
        ("pack", "list"),
        ("pack", "show"),
        ("pack", "set"),
        ("pack", "clear"),
        ("retrieval", "query"),
        ("retrieval", "index"),
        ("research", "plan"),
        ("report", "person"),
        ("report", "argument"),
        ("serve",),
        ("desktop",),
    }
)

#: Implemented operations. Populated as milestones land.
HANDLERS: dict[CommandPath, Handler] = {
    ("db", "init"): handle_db_init,
    ("db", "backup"): handle_db_backup,
    ("db", "restore"): handle_db_restore,
    ("capture", "media"): handle_capture_media,
    ("capture", "evidence"): handle_capture_evidence,
    ("gedcom", "inspect"): handle_gedcom_inspect,
    ("gedcom", "import"): handle_gedcom_import,
    ("gedcom", "export"): handle_gedcom_export,
    ("review", "queue"): handle_review_queue,
    ("review", "accept"): handle_review_accept,
    ("review", "reject"): handle_review_reject,
    ("archive", "providers"): handle_archive_providers,
    ("archive", "search"): handle_archive_search,
    ("archive", "fetch"): handle_archive_fetch,
    ("merge", "queue"): handle_merge_queue,
    ("merge", "suggest"): handle_merge_suggest,
    ("merge", "accept"): handle_merge_accept,
    ("merge", "reject"): handle_merge_reject,
    ("tree",): handle_tree,
    ("person",): handle_person,
    ("chain",): handle_chain,
    ("conflicts",): handle_conflicts,
    ("conflicts", "scan"): handle_conflicts_scan,
    ("coverage",): handle_coverage,
    ("privacy", "living"): handle_privacy_living,
    ("privacy", "decide"): handle_privacy_decide,
    ("privacy", "derive"): handle_privacy_derive,
    ("privacy", "erase"): handle_privacy_erase,
    ("privacy", "export"): handle_privacy_export,
    ("pack", "list"): handle_pack_list,
    ("pack", "show"): handle_pack_show,
    ("pack", "set"): handle_pack_set,
    ("pack", "clear"): handle_pack_clear,
    ("retrieval", "query"): handle_retrieval_query,
    ("retrieval", "index"): handle_retrieval_index,
    ("research", "plan"): handle_research_plan,
    ("report", "person"): handle_report_person,
    ("report", "argument"): handle_report_argument,
    ("ai", "preflight"): handle_ai_preflight,
    ("ai", "transcribe"): handle_ai_transcribe,
    ("ai", "draft"): handle_ai_draft,
    ("serve",): handle_serve,
    ("desktop",): handle_desktop,
}

#: Commands the parser accepts but no handler implements yet. Empty since Task 1.17: every verb in
#: SPEC §8 is wired, so a stub can no longer be mistaken for working software.
STUBS: Final[dict[CommandPath, str]] = {}


def ensure_stream_utf8(stream: object) -> bool:
    """Force ``stream`` to UTF-8; report whether it was reconfigured.

    Windows consoles default to cp1252, which mangles accented names — Muñoz, Wójcik, Lefèvre.
    Streams without a ``reconfigure`` method are left untouched rather than raised on.
    """
    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return False
    try:
        reconfigure(encoding="utf-8")
    except (OSError, ValueError):  # detached or closed stream
        return False
    return True


def unrouted_commands() -> set[CommandPath]:
    """Promised operations that are neither implemented nor declared as stubs."""
    return set(COMMAND_PATHS) - set(HANDLERS) - set(STUBS)


def double_declared_commands() -> set[CommandPath]:
    """Operations both implemented and still marked as stubs (a bookkeeping bug)."""
    return set(HANDLERS) & set(STUBS)


def command_path(args: argparse.Namespace) -> CommandPath | None:
    """Reduce parsed arguments to a command path; ``None`` when invoked with no command."""
    group = getattr(args, "command", None)
    if not isinstance(group, str):
        return None
    action = getattr(args, "action", None)
    if isinstance(action, str):
        return (group, action)
    return (group,)


def _add_ai_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `ai` group: what the model server is, what it read, and what it drafted."""

    ai = subparsers.add_parser(
        "ai",
        help="the local model server: what it is, what it can do, and what it transcribed",
    )
    ai_actions = ai.add_subparsers(dest="action", metavar="<action>", required=True)

    ai_preflight = ai_actions.add_parser(
        "preflight", help="check the local server, loaded model, vision and embedding support"
    )
    ai_preflight.add_argument(
        "--backend",
        default=None,
        help="lmstudio or strata (default: $GPRO_AI_BACKEND, else lmstudio)",
    )
    ai_preflight.add_argument(
        "--base-url",
        default=None,
        help="server root; defaults to the backend's own environment variable",
    )
    ai_preflight.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="seconds each probe waits before giving up (default: %(default)s)",
    )

    ai_transcribe = ai_actions.add_parser(
        "transcribe",
        help="read one page image: transcription, extraction, proposals in the queue",
    )
    ai_transcribe.add_argument("image", help="the photograph or scan to read")
    ai_transcribe.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    ai_transcribe.add_argument(
        "--backend", default=None, help="lmstudio or strata (default: the configured backend)"
    )
    ai_transcribe.add_argument("--base-url", default=None, help="server root override")
    ai_transcribe.add_argument(
        "--source", required=True, help="the source the page belongs to (SRC-...)"
    )
    ai_transcribe.add_argument(
        "--person", required=True, help="who the proposals are about (PER-...)"
    )
    ai_transcribe.add_argument(
        "--record-type",
        default=DEFAULT_RECORD_TYPE,
        help="what kind of record the page is (default: %(default)s)",
    )
    ai_transcribe.add_argument(
        "--page", type=int, default=1, help="page number within the source (default: %(default)s)"
    )
    ai_transcribe.add_argument(
        "--media-library",
        default=DEFAULT_MEDIA_LIBRARY,
        help="where captured pages are stored (default: %(default)s)",
    )
    ai_transcribe.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="seconds the model may take, capped at 300 (default: %(default)s)",
    )

    ai_draft = ai_actions.add_parser(
        "draft",
        help="draft a proof argument for one conclusion from the chain the gate already built",
    )
    ai_draft.add_argument("claim_id", help="the conclusion to argue for (CLM-...)")
    ai_draft.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    ai_draft.add_argument(
        "--backend", default=None, help="lmstudio or strata (default: the configured backend)"
    )
    ai_draft.add_argument("--base-url", default=None, help="server root override")
    ai_draft.add_argument(
        "--out", default=None, help="write the draft to this Markdown file instead of stdout only"
    )
    ai_draft.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_DRAFT_TIMEOUT,
        help="seconds the model may take (default: %(default)s)",
    )


def _add_capture(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `capture` group: manual intake, both commands writing research rows honestly."""
    capture = subparsers.add_parser("capture", help="manual intake: scans and hand-entered facts")
    capture_actions = capture.add_subparsers(dest="action", metavar="<action>", required=True)

    capture_media = capture_actions.add_parser(
        "media", help="store a scan or photo in the media library by content address"
    )
    capture_media.add_argument("file", help="path to the file to capture")
    capture_media.add_argument("--person", help="live person id to link the file to (PER-…)")
    capture_media.add_argument("--claim", help="live conclusion id to link the file to (CLM-…)")
    capture_media.add_argument(
        "--role", default="depicts", help="how the file relates to its owner (default: %(default)s)"
    )
    capture_media.add_argument(
        "--url",
        help="address the saved bytes came from (provenance only; capture never fetches)",
    )
    capture_media.add_argument(
        "--mime", help="content type, when the file name does not say it (image/jpeg)"
    )
    capture_media.add_argument(
        "--library",
        default=DEFAULT_LIBRARY,
        help="media library directory (default: %(default)s)",
    )
    capture_media.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    capture_evidence = capture_actions.add_parser(
        "evidence", help="type a fact from a record: citation, extract, conclusion"
    )
    capture_evidence.add_argument("--person", required=True, help="subject person id (PER-…)")
    capture_evidence.add_argument(
        "--type",
        required=True,
        choices=sorted(t.value for t in DEFAULT_EVIDENCE_TYPE),
        help="kind of conclusion this fact supports",
    )
    capture_evidence.add_argument(
        "--extract", required=True, help="what the record says, quoted as written"
    )
    capture_evidence.add_argument(
        "--citation", required=True, help="how to find the document again (mandatory)"
    )
    capture_evidence.add_argument("--title", required=True, help="what the document is")
    capture_evidence.add_argument(
        "--value", help="the asserted value, if distinct from the extract"
    )
    capture_evidence.add_argument("--date", help='event date, as written ("3 Jan 1884")')
    capture_evidence.add_argument(
        "--url", help="saved record address; it is written into the citation, not hidden beside it"
    )
    capture_evidence.add_argument(
        "--tier",
        type=int,
        choices=[1, 2, 3, 4, 5],
        default=int(DEFAULT_TIER),
        help="source tier 1=primary … 5=oral history (default: %(default)s)",
    )
    capture_evidence.add_argument(
        "--evidence-type",
        choices=sorted(t.value for t in EvidenceType),
        help="what the extract asserts (default follows --type)",
    )
    capture_evidence.add_argument(
        "--created", help='when the document itself was made, as written ("1884")'
    )
    capture_evidence.add_argument("--language", help="language of the record (gl, es, …)")
    capture_evidence.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )


def _generations(value: str) -> int:
    """A generation count the traversal can actually answer.

    Refused at the parser rather than deep in the store, so the failure reads as a usage error
    (exit 2) instead of a traceback from a database call (SPEC §13's depth ceiling).
    """
    try:
        count = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"--generations must be a whole number, got {value!r}"
        ) from exc
    if not 1 <= count <= MAX_TREE_GENERATIONS:
        raise argparse.ArgumentTypeError(
            f"--generations must be between 1 and {MAX_TREE_GENERATIONS}, got {count}"
        )
    return count


def _add_read_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `tree`, `person` and `chain` groups: read-only views (Task 1.13, Task 1.14)."""
    for name, help_text in (
        ("tree", "the tree around one person: bands, witness counts, and the gaps"),
        ("person", "one person: identity, the tree around them, and their chronology"),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("person", help="live person id (PER-…)")
        command.add_argument(
            "--generations",
            type=_generations,
            default=DEFAULT_TREE_GENERATIONS,
            help=(
                f"generations up and down to walk, 1-{MAX_TREE_GENERATIONS} (default: %(default)s)"
            ),
        )
        command.add_argument(
            "--include-unproven",
            action="store_true",
            help="draw links the evidence does not support as dashed edges",
        )
        command.add_argument(
            "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
        )

    chain = subparsers.add_parser(
        "chain",
        help=(
            "one conclusion's full provenance chain: verdict, witnesses, media, conflicts, "
            "the arithmetic behind the score, and the audit trail"
        ),
    )
    chain.add_argument("claim", help="live conclusion id (CLM-...)")
    chain.add_argument("--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)")


def _add_conflict_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `conflicts` group: read what is filed, or sweep and file what is not (Task 1.15)."""
    conflicts = subparsers.add_parser(
        "conflicts",
        help="the disagreements on file, and the sweep that finds them",
    )
    conflicts.add_argument("--person", help="only one live person (PER-...)")
    conflicts.add_argument(
        "--include-resolved",
        action="store_true",
        help="show settled disagreements too, not only the ones still blocking proof",
    )
    conflicts.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    conflict_actions = conflicts.add_subparsers(dest="action", metavar="<action>")
    scan = conflict_actions.add_parser(
        "scan",
        help=(
            "compare every live conclusion and file the pairs that cannot both be true "
            "(birth/death date and place, and the mother/father position for one child)"
        ),
    )
    scan.add_argument("--person", help="only one live person (PER-...)")
    scan.add_argument("--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)")


def _add_pack_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """`pack`: which region a database reads, and what that region declares (SPEC §7)."""
    pack = subparsers.add_parser(
        "pack",
        help="region packs: list them, inspect one, or bind one to a database",
    )
    pack_actions = pack.add_subparsers(dest="action", metavar="<action>", required=True)

    pack_list = pack_actions.add_parser(
        "list", help="every pack on disk and which one this database is using"
    )
    pack_list.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    pack_list.add_argument(
        "--packs-dir", help="packs directory (default: packs/, or $GPRO_PACKS_DIR)"
    )

    pack_show = pack_actions.add_parser("show", help="print one pack's validated declarations")
    pack_show.add_argument(
        "pack_id", help="pack id as the packs directory spells it (es-ES.galicia)"
    )
    pack_show.add_argument(
        "--packs-dir", help="packs directory (default: packs/, or $GPRO_PACKS_DIR)"
    )

    pack_set = pack_actions.add_parser(
        "set", help="bind a pack to a database so its vocabulary reads apply to it"
    )
    pack_set.add_argument("pack_id", help="pack id (es-ES/galicia)")
    pack_set.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    pack_set.add_argument(
        "--packs-dir", help="packs directory (default: packs/, or $GPRO_PACKS_DIR)"
    )

    pack_clear = pack_actions.add_parser(
        "clear", help="drop this database's pack and fall back to the shipped defaults"
    )
    pack_clear.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )


def _add_coverage_command(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `coverage` verb: source coverage plus the ranked research gaps (Task 1.17)."""
    coverage = subparsers.add_parser(
        "coverage",
        help=(
            "source coverage and the ranked research gaps: who has a source the gate can "
            "treat as proof, and the cheapest next step for each person who does not"
        ),
    )
    coverage.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    coverage.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_GAP_LIMIT,
        help="gaps to print (0 prints all of them; default: %(default)s)",
    )
    coverage.add_argument(
        "--json", action="store_true", help="emit the report as JSON instead of prose"
    )


def _add_privacy_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `privacy` group: who is living, and what may leave the machine (Task 2.1, AD-13)."""
    privacy = subparsers.add_parser(
        "privacy",
        help=(
            "living persons: what the records say, what the rule derives, and what an export "
            "withholds"
        ),
    )
    actions = privacy.add_subparsers(dest="action", metavar="<action>", required=True)

    living = actions.add_parser(
        "living", help="report each person's living verdict and the record behind it"
    )
    living.add_argument(
        "--year",
        type=int,
        default=date.today().year,
        help="the year the rule measures against (default: this year)",
    )
    living.add_argument("--include-retired", action="store_true", help="report retired people too")
    living.add_argument("--json", action="store_true", help="emit the report as JSON")
    living.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    decide = actions.add_parser(
        "decide",
        help="record a person's own verdict on whether someone is living",
    )
    decide.add_argument("person_id", help="person id (PER-...)")
    verdict = decide.add_mutually_exclusive_group(required=True)
    verdict.add_argument("--yes", action="store_true", help="this person is living")
    verdict.add_argument("--no", action="store_true", help="this person is not living")
    decide.add_argument("--note", help="why the decision was made; written to the audit trail")
    decide.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    derive = actions.add_parser(
        "derive",
        help="write the derived living flag for people nobody has decided about",
    )
    derive.add_argument(
        "--year",
        type=int,
        default=date.today().year,
        help="the year the rule measures against (default: %(default)s)",
    )
    derive.add_argument(
        "--include-retired", action="store_true", help="derive for retired people too"
    )
    derive.add_argument(
        "--dry-run", action="store_true", help="print what would be written, write nothing"
    )
    derive.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    export = actions.add_parser(
        "export",
        help="GDPR data export: every row the database holds about one person",
    )
    export.add_argument("person_id", help="person id (PER-...)")
    export.add_argument(
        "--format",
        choices=("json", "csv"),
        default="json",
        help="output shape (default: %(default)s)",
    )
    export.add_argument("--out", help="write to this file instead of printing to the terminal")
    export.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    erase = actions.add_parser(
        "erase",
        help="retire a person and every live conclusion about them (GDPR erasure, AD-13)",
    )
    erase.add_argument("person_id", help="person id (PER-...)")
    erase.add_argument(
        "--reason",
        default="erasure requested by the data subject",
        help="written to the audit trail beside every retired row",
    )
    erase.add_argument(
        "--dry-run", action="store_true", help="report the scope of the erasure, write nothing"
    )
    erase.add_argument("--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)")


def _add_report_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `report` group: a printable research report and one conclusion's proof argument."""
    report = subparsers.add_parser(
        "report",
        help=(
            "printable HTML: a research report for one person, or the proof argument for one "
            "conclusion"
        ),
    )
    actions = report.add_subparsers(dest="action", metavar="<action>", required=True)

    person_report = actions.add_parser(
        "person", help="chronology, verdicts, disagreements and next steps for one person"
    )
    person_report.add_argument("person_id", help="person id (PER-...)")
    person_report.add_argument(
        "--year",
        type=int,
        default=date.today().year,
        help="the year the living rule measures against (default: %(default)s)",
    )
    person_report.add_argument(
        "--out", help="write the page to this file instead of printing it to the terminal"
    )
    person_report.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    argument_report = actions.add_parser(
        "argument",
        help="one conclusion as a proof argument: claim, witnesses, conflicts, arithmetic, gaps",
    )
    argument_report.add_argument("claim_id", help="conclusion id (CLM-...)")
    argument_report.add_argument(
        "--out", help="write the page to this file instead of printing it to the terminal"
    )
    argument_report.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )


def _add_gedcom_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `gedcom` group: inspect, import and export (Tasks 1.4, 1.5, 1.16)."""
    gedcom = subparsers.add_parser("gedcom", help="inspect, import and export GEDCOM files")
    gedcom_actions = gedcom.add_subparsers(dest="action", metavar="<action>", required=True)

    gedcom_inspect = gedcom_actions.add_parser(
        "inspect", help="parse report: records, unknown vendor tags, repair plan"
    )
    gedcom_inspect.add_argument("file", help="path to a .ged file")

    gedcom_import = gedcom_actions.add_parser("import", help="import a GEDCOM into the database")
    gedcom_import.add_argument("file", help="path to a .ged file")
    gedcom_import.add_argument(
        "--dry-run", action="store_true", help="report what would be written, write nothing"
    )
    gedcom_import.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    gedcom_export = gedcom_actions.add_parser(
        "export", help="write the database out as GEDCOM 5.5.1, with a report of what is lost"
    )
    gedcom_export.add_argument("file", help="path to write the .ged file to")
    gedcom_export.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    gedcom_export.add_argument(
        "--dry-run", action="store_true", help="report what the file would hold, write nothing"
    )
    gedcom_export.add_argument(
        "--include-living",
        action="store_true",
        help="export people flagged living with their dates and places (redaction is the default)",
    )


def _add_archive_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The M3 public archive discovery commands."""
    archive = subparsers.add_parser("archive", help="search and fetch records from free archives")
    actions = archive.add_subparsers(dest="action", metavar="<action>", required=True)
    actions.add_parser("providers", help="list providers and the terms checks governing them")

    search = actions.add_parser("search", help="search a registered archive")
    search.add_argument("name", help="person name as recorded")
    search.add_argument("--provider", default="openarchieven")
    search.add_argument("--birth-year", type=int)
    search.add_argument("--death-year", type=int)
    search.add_argument("--event-place")
    search.add_argument("--birth-place")
    search.add_argument("--country")
    search.add_argument("--archive")
    search.add_argument("--record-type")
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--limit", type=int, default=25)

    fetch = actions.add_parser("fetch", help="fetch a record by its provider reference")
    fetch.add_argument("provider")
    fetch.add_argument("reference")


def _add_retrieval_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `retrieval` group: hybrid search and evidence retrieval."""
    retrieval = subparsers.add_parser("retrieval", help="hybrid search and retrieval of evidence")
    retrieval_actions = retrieval.add_subparsers(dest="action", metavar="<action>", required=True)

    query = retrieval_actions.add_parser("query", help="run a hybrid search query")
    query.add_argument("question", help="research question to query")
    query.add_argument(
        "--db",
        default=DEFAULT_DB_PATH,
        help="database file (default: %(default)s)",
    )
    query.add_argument(
        "--max-results",
        type=int,
        default=20,
        help="maximum number of results (default: %(default)s)",
    )
    query.add_argument(
        "--token-budget",
        type=int,
        default=None,
        help="token cap for the evidence package (default: the loaded model's context length)",
    )
    query.add_argument(
        "--embeddings",
        dest="use_embeddings",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="score with the vector half as well (default: on; --no-embeddings is lexical-only)",
    )
    query.set_defaults(handler=handle_retrieval_query)

    index = retrieval_actions.add_parser(
        "index",
        help="fill the embedding vectors the search compares against (loads the CPU model)",
    )
    index.add_argument(
        "--db",
        default=DEFAULT_DB_PATH,
        help="database file (default: %(default)s)",
    )
    index.add_argument(
        "--limit",
        type=int,
        default=None,
        help="index at most this many rows per table (default: every row without a vector)",
    )
    index.add_argument(
        "--reindex",
        action="store_true",
        help="replace existing vectors first (needed when the embedding model changed)",
    )
    index.set_defaults(handler=handle_retrieval_index)


def _add_research_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `research` group: deterministic research planning."""
    research = subparsers.add_parser("research", help="research planning commands")
    research_actions = research.add_subparsers(dest="action", metavar="<action>", required=True)

    plan = research_actions.add_parser("plan", help="generate a deterministic research plan")
    plan.add_argument("question", help="research question")
    plan.add_argument(
        "--db",
        default=DEFAULT_DB_PATH,
        help="database file (default: %(default)s)",
    )
    plan.set_defaults(handler=handle_research_plan)


def _add_merge_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The M3 identity merge-candidate queue and its human decisions."""
    merge = subparsers.add_parser(
        "merge", help="review source-backed identity candidates; no automatic person merging"
    )
    actions = merge.add_subparsers(dest="action", metavar="<action>", required=True)

    queue = actions.add_parser("queue", help="list pending identity candidates")
    queue.add_argument("--person", help="restrict to a candidate containing this person id")
    queue.add_argument("--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)")

    suggest = actions.add_parser(
        "suggest", help="queue a source-backed pair using deterministic observed signals"
    )
    suggest.add_argument("person_a", help="first person id")
    suggest.add_argument("person_b", help="second person id")
    suggest.add_argument("--provider", required=True, help="registered provider id")
    suggest.add_argument("--reference", required=True, help="provider record reference")
    suggest.add_argument(
        "--signals",
        required=True,
        help="JSON object with signal names mapped to values in [0, 1]",
    )
    suggest.add_argument("--note", required=True, help="what source-backed comparison was observed")
    suggest.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    accept = actions.add_parser(
        "accept", help="record a human confirmation; this does not merge Person rows"
    )
    accept.add_argument("id", help="candidate id (CND-…)")
    accept.add_argument("--note", required=True, help="why this identity is confirmed")
    accept.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    reject = actions.add_parser("reject", help="reject a candidate; both people remain distinct")
    reject.add_argument("id", help="candidate id (CND-…)")
    reject.add_argument("--note", required=True, help="why this is not the same person")
    reject.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )


def _add_review_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """The `review` group: the queue, and the two decisions it takes (Task 1.12)."""

    # --- review ----------------------------------------------------------------
    review = subparsers.add_parser(
        "review", help="the queue: decide what a machine suggested, pending or decided"
    )
    review_actions = review.add_subparsers(dest="action", metavar="<action>", required=True)

    review_queue = review_actions.add_parser(
        "queue", help="list pending suggestions with the source and confidence behind each"
    )
    review_queue.add_argument(
        "--person", help="restrict to suggestions about one live person (PER-…)"
    )
    review_queue.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    review_accept = review_actions.add_parser(
        "accept",
        help="accept a suggestion: it becomes evidence and a draft hypothesis claim",
    )
    review_accept.add_argument("id", help="proposal id (PRS-…)")
    review_accept.add_argument(
        "--note", required=True, help="why this is accepted, in your own words"
    )
    review_accept.add_argument(
        "--value", help="the value you endorse, when it differs from what the model extracted"
    )
    review_accept.add_argument("--date", help='the date you endorse, as written ("12 May 1847")')
    review_accept.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    review_reject = review_actions.add_parser(
        "reject", help="reject a suggestion: nothing is written but the decision and its reason"
    )
    review_reject.add_argument("id", help="proposal id (PRS-…)")
    review_reject.add_argument("--note", required=True, help="why this is wrong")
    review_reject.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the argument parser. Exposed for tests and shell completion tooling."""
    parser = argparse.ArgumentParser(
        prog="gpro",
        description=(
            "Genealogy Pro — local-first, evidence-driven genealogy research.\n"
            "Every conclusion stays traceable to its sources."
        ),
        epilog=(
            "examples:\n"
            f"  gpro db init                      create + migrate {DEFAULT_DB_PATH}\n"
            "  gpro db backup --out backups/     lossless JSONL snapshot\n"
            "  gpro ai preflight                 probe the model server and report capabilities\n"
            "  gpro gedcom inspect tree.ged      parse report without touching the database\n"
            "  gpro gedcom import tree.ged       write the tree, or --dry-run to preview\n"
            "  gpro serve                        open the research workspace on localhost\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<group>")

    # --- db --------------------------------------------------------------------
    db = subparsers.add_parser("db", help="database lifecycle: init, backup, restore")
    db_actions = db.add_subparsers(dest="action", metavar="<action>", required=True)

    db_init = db_actions.add_parser("init", help="create the database and apply migrations")
    db_init.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    db_backup = db_actions.add_parser("backup", help="write a lossless JSONL snapshot")
    db_backup.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )
    db_backup.add_argument(
        "--out", default="backups/", help="output directory (default: %(default)s)"
    )

    db_restore = db_actions.add_parser("restore", help="restore a snapshot into an empty database")
    db_restore.add_argument("--in", dest="archive", required=True, help="snapshot file to restore")
    db_restore.add_argument(
        "--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)"
    )

    _add_ai_commands(subparsers)

    # --- gedcom ----------------------------------------------------------------
    _add_gedcom_commands(subparsers)

    _add_capture(subparsers)

    _add_review_commands(subparsers)
    _add_archive_commands(subparsers)
    _add_merge_commands(subparsers)
    _add_retrieval_commands(subparsers)
    _add_research_commands(subparsers)

    _add_read_commands(subparsers)

    _add_conflict_commands(subparsers)

    _add_coverage_command(subparsers)
    _add_privacy_commands(subparsers)

    _add_report_commands(subparsers)

    _add_pack_commands(subparsers)

    # --- serve -----------------------------------------------------------------
    serve = subparsers.add_parser("serve", help="run the API and web workspace on localhost")
    serve.add_argument("--db", default=DEFAULT_DB_PATH, help="database file (default: %(default)s)")
    serve.add_argument(
        "--host",
        default="127.0.0.1",
        help="bind address (default: %(default)s; loopback only by design)",
    )
    serve.add_argument("--port", type=int, default=8765, help="bind port (default: %(default)s)")
    serve.add_argument("--reload", action="store_true", help="autoreload the API on source changes")
    serve.add_argument(
        "--web-dir",
        default=str(DEFAULT_WEB_DIR),
        help="built SPA to serve (default: %(default)s); the API runs without it",
    )

    # --- desktop ----------------------------------------------------------------
    desktop = subparsers.add_parser(
        "desktop", help="open the native desktop window with the local workspace"
    )
    desktop.add_argument(
        "--web-dir",
        default=None,
        help="built SPA to serve (default: bundled or web/dist)",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns a process exit code; ``--help``/``--version`` raise ``SystemExit``."""
    ensure_stream_utf8(sys.stdout)
    ensure_stream_utf8(sys.stderr)

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return EXIT_OK

    path = command_path(args)
    assert path is not None  # argparse guarantees a group was matched above

    handler = HANDLERS.get(path)
    if handler is not None:
        return handler(args)

    reason = STUBS.get(path)
    if reason is not None:
        print(
            f"gpro {' '.join(path)}: not implemented yet — lands in {reason}.",
            file=sys.stderr,
        )
        return EXIT_NOT_IMPLEMENTED

    #: A command the parser declares that the handler table does not answer: a bookkeeping bug,
    #: reported as a usage error rather than a traceback (SPEC 11). Both dispatcher guards return a
    #: code instead of raising, so `sys.exit(main())` is the only exit in the process.
    print(f"gpro: no handler registered for `{' '.join(path)}`", file=sys.stderr)
    return EXIT_USAGE_ERROR


if __name__ == "__main__":  # pragma: no cover - exercised via the `gpro` console script
    sys.exit(main())
