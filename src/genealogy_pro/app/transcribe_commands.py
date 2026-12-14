"""`gpro ai transcribe`: the corridor from a page image to proposals in the queue (Task 1.19).

SPEC §14 acceptance 2 is the sentence this module exists for: "A photo/scan of a handwritten note:
the VLM transcription produces text with per-segment confidence, extraction produces field
proposals, and the review queue shows them with accept/edit/reject." Every step is the shipped
component — `capture.media` for the bytes, `ai.transcription` for the segments, `ai.extraction` for
the fields, `review.intake` for the queue entries — so the corridor is a composition, not a second
implementation of any of them.

Two rules decide the shape of the code:

* **No research row is written before the model has answered twice.** Transcription and extraction
  run before any proposal is written, so a model that fails halfway leaves no half-record behind
  (SPEC §6 rule 5, SPEC §12 "a failed transaction rolls back with nothing half-written"). The
  page's own media row is the exception: SPEC §12 requires a transcription to run only on a
  captured image.
* **Segments and proposals commit together.** A proposal citing a transcript segment that was never
  stored is a chain leg pointing at nothing.

The AI side never writes: `ai/` reaches the database only through `ai/guard.py`'s read-only
connection. The writes here are the researcher's, made with a normal connection on the model's
behalf — which is exactly the distinction SPEC §6 rule 1 draws, and the reason the audit trail
records the actor as an AI suggestion rather than a user action.
"""

from __future__ import annotations

import argparse
import dataclasses
import signal
import sqlite3
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Final

from genealogy_pro.ai.arrivals import ARRIVAL_PROMPT_HASH, extract_arrivals
from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.extraction import CitationPackage, extract_record
from genealogy_pro.ai.lmstudio import (
    AiError,
    ChatClient,
    HttpTransport,
    ModelCapabilities,
    Preflight,
    TokenBudget,
)
from genealogy_pro.ai.transcription import (
    ImagePage,
    TranscriptionAnswer,
    TranscriptionCancelled,
    TranscriptionSettings,
    review_band,
    transcribe_page,
    transcription_budget,
)
from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.capture.media import AddedMedia, CaptureOptions, add_file, guess_mime
from genealogy_pro.domain.entities import Person, Source
from genealogy_pro.domain.enums import ActorKind
from genealogy_pro.review.arrivals import (
    ALIAS_HASH,
    ARRIVAL_RECORD_TYPES,
    PARSER_ID,
    ArrivalContext,
    ArrivalRow,
    parse_arrivals,
    plan_arrivals,
)
from genealogy_pro.review.intake import IntakeContext, IntakeReport, proposals_from_extraction
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.repositories import (
    PersonRepository,
    ProposalRepository,
    RecordNotFoundError,
    RepositoryError,
    SourceRepository,
    TranscriptRepository,
)

#: The record type is the researcher's claim, not the model's guess (SPEC §12 forbids inferring a
#: type from content), so this is only the default when nobody names one.
DEFAULT_RECORD_TYPE: Final[str] = "parish_baptism"
DEFAULT_MEDIA_LIBRARY: Final[str] = "data/media"


def _open_or_refuse(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        print(
            f"gpro ai transcribe: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro ai transcribe: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _vision_backend(
    name: str | None, base_url: str | None
) -> tuple[Preflight, ModelCapabilities] | None:
    """Probe the chosen backend and return the model that may read a page, or None.

    The refusal is printed rather than returned as a code, because SPEC §12's rule — "VLM
    transcription on an image without a vision model must be refused with a named reason" — is a
    sentence a researcher reads, not a value a caller compares.
    """
    backend = resolve_backend(name)
    report = backend.probe(base_url if base_url is not None else backend.base_url(), timeout=120.0)
    if not report.available:
        print(
            f"gpro ai transcribe: {backend.name} is not reachable ({report.reason})",
            file=sys.stderr,
        )
        if report.guidance:
            print(f"  to enable: {report.guidance}", file=sys.stderr)
        return None

    vision = report.vision_model
    if vision is None:
        loaded = ", ".join(model.model_id for model in report.selected_models()) or "nothing"
        print(
            f"gpro ai transcribe: {backend.name} is serving no vision-capable model (loaded: "
            f"{loaded}) — transcription stays off rather than guessing at pixels with a text-only "
            f"model (SPEC 12); load a VLM and re-run "
            f"`gpro ai preflight --backend {backend.name}`",
            file=sys.stderr,
        )
        if report.note:
            print(f"  what the server said: {report.note}", file=sys.stderr)
        return None
    return report, vision


def _page_confidence(answer: TranscriptionAnswer) -> int:
    """The page's confidence in SPEC §5's 0-100 band scale.

    The minimum, not the mean: one confident line must not vouch for a smear, so the least legible
    segment sets the ceiling for everything the page is asked to support.
    """
    return round(min(segment.confidence for segment in answer.segments) * 100)


def render_transcription(answer: TranscriptionAnswer) -> list[str]:
    """One line per segment: what the model read, how sure it is, and which band that is.

    The number is printed without a percent sign, the same way the chain view prints it (Task
    1.14): a model's own certainty about one line is not a proof score, and rendering it as
    `92%` invites the reading it does not deserve (SPEC 5).
    """
    lines = [f"transcription by {answer.model}:"]
    for index, segment in enumerate(answer.segments, start=1):
        lines.append(
            f"  {index:>3}. {round(segment.confidence * 100):>3}  "
            f"[{review_band(segment.confidence)}]  {segment.text}"
        )
    return lines


@dataclasses.dataclass(frozen=True, slots=True)
class PageJob:
    """Everything one page needs read, in one object.

    Ten values that always travel together — the server, the model, the bytes, the citation, the
    person, the type — would otherwise be ten positional arguments at every call site, which is
    how a corridor like this quietly starts dropping one of them.
    """

    client: ChatClient
    budget: TokenBudget
    vision: ModelCapabilities
    page: ImagePage
    source: Source
    person: Person
    record_type: str
    media_id: str
    page_number: int
    timeout: float
    cancel: threading.Event | None = None


def _research_context(
    conn: sqlite3.Connection, person_id: str, source_id: str
) -> tuple[Person, Source] | None:
    """The two rows a proposal needs to exist, or a printed reason it does not.

    SPEC §12: "an AI extraction with no source or person attached must not be accepted". Checking
    both before the model is called means a wasted GPU cycle never happens on a request the queue
    would refuse anyway.
    """
    person = PersonRepository(conn).get(person_id)
    if person is None:
        print(
            f"gpro ai transcribe: person {person_id} is not in the tree; a proposal has to be "
            "about somebody (SPEC 6 rule 2)",
            file=sys.stderr,
        )
        return None
    source = SourceRepository(conn).get(source_id)
    if source is None:
        print(
            f"gpro ai transcribe: source {source_id} does not exist; every proposal must cite a "
            "source (SPEC 6 rule 2); record the citation first with `gpro capture evidence`",
            file=sys.stderr,
        )
        return None
    return person, source


def _read_the_page(job: PageJob) -> tuple[TranscriptionAnswer, IntakeReport]:
    """Transcribe, extract, and build the queue entries — writing nothing."""
    answer = transcribe_page(
        job.client,
        model=job.vision.model_id,
        page=job.page,
        budget=job.budget,
        settings=TranscriptionSettings(timeout=job.timeout, cancel=job.cancel),
    )
    transcript = "\n".join(segment.text for segment in answer.segments)
    if job.record_type in ARRIVAL_RECORD_TYPES:
        return answer, _arrival_intake(job, transcript)
    record = extract_record(
        job.client,
        model=answer.model,
        transcript=transcript,
        package=CitationPackage.from_text(
            # Everything the model was shown is what it is allowed to reference: the citation and
            # the page it read. The citation alone would reject every name a baptism register
            # contains, and the guarantee (SPEC 6 rule 2) is about invention, not about the
            # citation string being the only text in the room.
            f"{job.source.citation}\n{transcript}",
            identifiers=(job.source.id, job.person.id),
        ),
        budget=job.budget,
    )
    return answer, proposals_from_extraction(
        record,
        IntakeContext(
            source_id=job.source.id,
            subject_person_id=job.person.id,
            record_type=job.record_type,
            model_id=answer.model,
            prompt_hash=answer.prompt_hash,
            confidence=_page_confidence(answer),
            media_id=job.media_id,
            page_number=job.page_number,
        ),
    )


def _arrival_intake(job: PageJob, transcript: str) -> IntakeReport:
    """The web upload's arrival rules, applied to a transcribed page.

    A delimited table is read with no model; free text goes through the arrival extractor,
    which checks every value against its own row. A birth year on the page is not an arrival
    date: only the row's arrival field becomes the proposal's date.
    """
    parsed = parse_arrivals(transcript)
    rows = parsed.rows
    model_id = PARSER_ID
    prompt_hash = ALIAS_HASH
    if not rows:
        extracted = extract_arrivals(
            job.client,
            model=job.vision.model_id,
            transcript=transcript,
            package=CitationPackage.from_text(
                f"{job.source.citation}\n{transcript}",
                identifiers=(job.source.id, job.person.id),
            ),
            budget=job.budget,
        )
        rows = tuple(
            ArrivalRow(
                name=row.name,
                age=row.age,
                origin=row.origin,
                birth_place=row.birth_place,
                departure_port=row.departure_port,
                ship=row.ship,
                arrival_date=row.arrival_date,
                destination=row.destination,
                quote=row.quote,
                heading_quote=row.heading_quote,
            )
            for row in extracted
        )
        model_id = job.vision.model_id
        prompt_hash = ARRIVAL_PROMPT_HASH
    if not rows:
        return IntakeReport(
            proposals=(),
            skipped=(parsed.reason or "no arrival row could be read from the page",),
        )
    plan = plan_arrivals(
        rows,
        person=job.person,
        context=ArrivalContext(
            source_id=job.source.id,
            subject_person_id=job.person.id,
            media_id=job.media_id,
            page_number=job.page_number,
            model_id=model_id,
            prompt_hash=prompt_hash,
        ),
        stated_total=parsed.stated_total,
    )
    skipped = [outcome.reason for outcome in plan.outcomes if outcome.status == "not_proposed"]
    if plan.warning:
        skipped.append(plan.warning)
    return IntakeReport(proposals=plan.proposals, skipped=tuple(skipped))


def _write_corridor(
    conn: sqlite3.Connection,
    captured: AddedMedia,
    answer: TranscriptionAnswer,
    intake: IntakeReport,
) -> None:
    """Store the segments and the proposals as one transaction, or nothing at all."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        segments = TranscriptRepository(conn, ActorKind.AI_SUGGESTION).record(
            captured.media_id,
            [(segment.text, round(segment.confidence * 100)) for segment in answer.segments],
            model_id=answer.model,
            prompt_hash=answer.prompt_hash,
        )
        segment_ids = tuple(segment.id for segment in segments)
        queue = ProposalRepository(conn, ActorKind.AI_SUGGESTION)
        for proposal in intake.proposals:
            queue.record(dataclasses.replace(proposal, transcript_segment_ids=segment_ids))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _run_with_cancel(
    run: Callable[[threading.Event], tuple[TranscriptionAnswer, IntakeReport]],
) -> tuple[TranscriptionAnswer, IntakeReport]:
    """Run the corridor, and let Ctrl-C abort it.

    SPEC 6 rule 3 lists cancellation as part of the AI contract, and SPEC 11 tests it as "cancel
    during generation; nothing is written". The handler only sets an event; `transcribe_page`
    checks it before sending and again after an answer arrives. The previous handler is restored on
    the way out, so a cancelled run does not leave the process with a handler that nobody expects.
    """
    cancel = threading.Event()
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda _signum, _frame: cancel.set())
    try:
        return run(cancel)
    finally:
        signal.signal(signal.SIGINT, previous)


def _read_one_page(
    conn: sqlite3.Connection, args: argparse.Namespace, image: Path
) -> tuple[AddedMedia, TranscriptionAnswer, IntakeReport] | None:
    """Everything up to the write: check the rows, probe the server, read the page.

    Returns None when a guard refused the run, with the reason already printed by the helper that
    refused it. The context checks come before the probe on purpose (SPEC 12): a proposal with no
    person or source could never be adjudicated, so it should not cost a GPU cycle.
    """
    context = _research_context(conn, str(args.person), str(args.source))
    if context is None:
        return None
    person, source = context

    probe = _vision_backend(args.backend, args.base_url)
    if probe is None:
        return None
    report, vision = probe

    captured = add_file(
        conn, image, str(args.media_library), CaptureOptions(mime=guess_mime(image.name))
    )
    answer, intake = _run_with_cancel(
        lambda cancel: _read_the_page(
            PageJob(
                client=ChatClient(HttpTransport(), report.base_url),
                budget=transcription_budget(vision.context_length),
                vision=vision,
                page=ImagePage(image=captured.path.read_bytes(), mime=captured.mime_type),
                source=source,
                person=person,
                record_type=str(args.record_type),
                media_id=captured.media_id,
                page_number=args.page,
                timeout=args.timeout,
                cancel=cancel,
            )
        )
    )
    return captured, answer, intake


def handle_ai_transcribe(args: argparse.Namespace) -> int:
    """Transcribe one image, extract its fields, and queue the proposals. Exit 0 or 4.

    Exit 4 is a refusal with a named reason: no database, no image, no such person, no such source,
    no server, no vision model, a Ctrl-C, or a model that answered in a shape the contract does not
    describe. SPEC §12's rule that "an AI extraction with no source or person attached must not be
    accepted" is checked before the server is contacted at all.
    """
    image = Path(str(args.image))
    if not image.is_file():
        print(f"gpro ai transcribe: no image at {image}", file=sys.stderr)
        return EXIT_FAILURE

    conn = _open_or_refuse(Path(str(args.db)))
    if conn is None:
        return EXIT_FAILURE

    try:
        outcome = _read_one_page(conn, args, image)
        if outcome is not None:
            captured, answer, intake = outcome
            _write_corridor(conn, captured, answer, intake)
    except TranscriptionCancelled as exc:
        print(
            f"gpro ai transcribe: {exc}; the transcription is discarded and nothing reaches "
            "the review queue",
            file=sys.stderr,
        )
        return EXIT_FAILURE
    except (AiError, OSError, RecordNotFoundError, RepositoryError) as exc:
        print(f"gpro ai transcribe: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    if outcome is None:
        return EXIT_FAILURE

    for line in render_transcription(answer):
        print(line)
    print(f"queued {len(intake.proposals)} proposal(s), all pending review")
    for reason in intake.skipped:
        print(f"  not queued: {reason}")
    if not intake.proposals:
        print(
            "  the page produced nothing the corridor could propose; the transcription is still "
            "recorded against the media object, and a person reads it"
        )
    return EXIT_OK
