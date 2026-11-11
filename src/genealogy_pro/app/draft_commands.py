"""`gpro ai draft`: a proof argument for one conclusion, drafted and then checked (Task 1.21).

SPEC §1 story 6 is the sentence this command serves: "I generate a research report and a GPS-style
proof argument." SPEC §6's capability table puts narrative drafting under one condition — prose
"from a deterministic evidence package only" — and this module is where that condition is enforced
end to end: the package comes from `app.chain_view.load_chain`, the same read the CLI and the API
use, so a draft is argued from the chain the researcher sees rather than from a second, looser
reading of it.

Two design choices follow from SPEC §6 rule 1, "no AI output may ever be written directly to
research rows":

* the database is opened through `ai/guard.py`'s read-only connection, so drafting cannot write
  even if a future caller tries;
* the draft goes to stdout or to a file the researcher names. It is never a row, and the verdict in
  its header is the gate's own sentence (SPEC §5), not the model's.
"""

from __future__ import annotations

import argparse
import signal
import sqlite3
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Final

from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.guard import open_read_only
from genealogy_pro.ai.lmstudio import AiError, ChatClient, HttpTransport, Preflight
from genealogy_pro.ai.narrative import (
    Draft,
    DraftRefused,
    DraftSettings,
    draft_proof_argument,
    drafting_budget,
    render_draft,
)
from genealogy_pro.app.chain_view import load_chain
from genealogy_pro.app.draft_package import build_package
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.app.privacy_view import judgement_for
from genealogy_pro.evidence.chain import ProvenanceChain
from genealogy_pro.storage.engine import EngineError

#: A proof argument is read, argued over and filed. Its length is bounded by the model's own
#: response ceiling, which `drafting_budget` caps; the timeout is the plain one for a text call,
#: not the 300 s SPEC §6 rule 3 reserves for transcription.
DEFAULT_DRAFT_TIMEOUT: Final[float] = 120.0


def _open_read_only_or_refuse(db_path: Path) -> sqlite3.Connection | None:
    """Open the database the way the AI layer is allowed to: read-only, or not at all.

    A missing file is named rather than created. `ai/guard.py` is the only door the AI layer has to
    the database, and using it here means the guarantee is structural: no write is possible from
    this command, so SPEC §6 rule 1 does not depend on the next person remembering it.
    """
    if not db_path.exists():
        print(
            f"gpro ai draft: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return open_read_only(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro ai draft: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _chat_backend(
    name: str | None, base_url: str | None
) -> tuple[Preflight, str, int | None] | None:
    """Probe the chosen backend and return the model that can write prose, or None with a reason.

    Drafting needs a chat model, not a vision model: the evidence is already text. A server serving
    only embedding models is reported as such rather than silently asked to write an argument.
    """
    backend = resolve_backend(name)
    report = backend.probe(base_url if base_url is not None else backend.base_url())
    if not report.available:
        print(
            f"gpro ai draft: {backend.name} is not reachable ({report.reason})",
            file=sys.stderr,
        )
        if report.guidance:
            print(f"  to enable: {report.guidance}", file=sys.stderr)
        return None

    model = next(
        (entry for entry in report.selected_models() if not entry.embeddings),
        None,
    )
    if model is None:
        loaded = ", ".join(entry.model_id for entry in report.selected_models()) or "nothing"
        print(
            f"gpro ai draft: {backend.name} has no chat model loaded (loaded: {loaded}) — a "
            f"draft needs a model that writes text, not one that only embeds (SPEC 6 rule 6: AI "
            f"stays visibly off); load one and re-run "
            f"`gpro ai preflight --backend {backend.name}`",
            file=sys.stderr,
        )
        if report.note:
            print(f"  what the server said: {report.note}", file=sys.stderr)
        return None
    return report, model.model_id, model.context_length


def _chain_or_refuse(conn: sqlite3.Connection, claim_id: str) -> ProvenanceChain | None:
    chain = load_chain(conn, claim_id)
    if chain is None:
        print(
            f"gpro ai draft: no live conclusion {claim_id}; `gpro chain {claim_id}` says what is "
            "there instead",
            file=sys.stderr,
        )
        return None
    return chain


def _subject_is_living(conn: sqlite3.Connection, chain: ProvenanceChain) -> bool:
    """Whether the conclusion's subject is flagged living, and therefore redacted (AD-13).

    The verdict comes from the stored row, the same query an export runs. A draft is a file the
    researcher may email and a prompt the model server may be remote, so living detail has to be
    withheld here too — not only in the GEDCOM writer (SPEC §14 M2: every export surface).
    """
    judgement = judgement_for(conn, chain.subject_person_id)
    return bool(judgement and judgement.redact)


def _draft_with_cancel(run: Callable[[threading.Event], Draft]) -> Draft:
    """Ask for the argument, and let Ctrl-C stop the asking.

    SPEC 6 rule 3 lists cancellation as part of the AI contract, and SPEC 11 tests it as "cancel
    during generation; nothing is written". A proof argument is not written anywhere, so the
    guarantee here is that the half-finished prose never reaches the terminal or the file: the
    handler sets an event, `draft_proof_argument` checks it before sending and after the answer
    arrives, and this command prints only what a completed call returned. The previous SIGINT
    handler is restored on the way out so a later command in the same process is not left with a
    handler nobody expects.
    """
    cancel = threading.Event()
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda _signum, _frame: cancel.set())
    try:
        return run(cancel)
    finally:
        signal.signal(signal.SIGINT, previous)


def render_for_researcher(draft: Draft) -> list[str]:
    """The Markdown, plus the line a researcher needs before reading it."""
    lines = render_draft(draft).splitlines()
    if draft.prompt_tokens is not None or draft.completion_tokens is not None:
        lines.append(
            f"Tokens: {draft.prompt_tokens or 0} in, {draft.completion_tokens or 0} out "
            "(the package size is estimated; these counts came back from the server)"
        )
    return lines


def handle_ai_draft(args: argparse.Namespace) -> int:
    """Draft one conclusion's proof argument, guard it, print it or save it."""
    conn = _open_read_only_or_refuse(Path(str(args.db)))
    if conn is None:
        return EXIT_FAILURE
    try:
        chain = _chain_or_refuse(conn, str(args.claim_id))
        if chain is None:
            return EXIT_FAILURE

        probe = _chat_backend(args.backend, args.base_url)
        if probe is None:
            return EXIT_FAILURE
        report, model_id, context_length = probe

        budget = drafting_budget(context_length)
        try:
            draft = _draft_with_cancel(
                lambda cancel: draft_proof_argument(
                    ChatClient(HttpTransport(), report.base_url),
                    model=model_id,
                    package=build_package(chain, budget, redacted=_subject_is_living(conn, chain)),
                    budget=budget,
                    settings=DraftSettings(timeout=args.timeout, cancel=cancel),
                )
            )
        except (DraftRefused, AiError) as exc:
            print(f"gpro ai draft: {exc}", file=sys.stderr)
            return EXIT_FAILURE
    finally:
        conn.close()

    lines = render_for_researcher(draft)
    for line in lines:
        print(line)

    if args.out:
        out = Path(str(args.out))
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"gpro ai draft: could not write {out}: {exc}", file=sys.stderr)
            return EXIT_FAILURE
        print(f"saved to {out}")
    return EXIT_OK
