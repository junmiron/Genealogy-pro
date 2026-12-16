"""Working one research item: pasted results become pending proposals and one outcome.

The paste is the only executor this change ships. It reuses the document intake corridor, so a
pasted page is read exactly like an uploaded one, and then records the outcome in one place: the
log entry and the item's end are written together, after the proposals exist.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from genealogy_pro.app.document_intake import (
    DEFAULT_MEDIA_DIR,
    IngestedDocumentResult,
    LocalDocumentIntake,
)
from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome
from genealogy_pro.review.arrivals import parse_arrivals
from genealogy_pro.storage.research_runs import (
    ResearchItem,
    ResearchItemNotFoundError,
    ResearchRunError,
    ResearchRunRepository,
)

#: States an item can no longer be pasted into: it has already ended or is claimed.
_ENDED: frozenset[ResearchItemState] = frozenset(
    {ResearchItemState.DONE, ResearchItemState.SKIPPED, ResearchItemState.RUNNING}
)

#: The most rows a source returns on one page. A page at the limit may be cut short: a list that
#: looks complete when it is not is how a researcher cites an unseen record.
SOURCE_ROW_LIMITS: dict[str, int] = {"cemla": 100}

#: What a possibly-short page says, beside the page's own warning.
CUT_SHORT = "the source returned a full page; the list may be cut short"


def possibly_short(source_id: str, row_count: int) -> bool:
    """Whether this many rows is the source's page limit, so more may exist."""
    limit = SOURCE_ROW_LIMITS.get(source_id.rsplit("-", 1)[-1].lower())
    return limit is not None and row_count >= limit


@dataclass(frozen=True, slots=True)
class PastedResults:
    """What one pasted page produced, as the user sees it."""

    item_id: str
    outcome: ResearchLogOutcome
    state: ResearchItemState
    rows: tuple[str, ...]
    reasons: tuple[str, ...]
    warning: str | None
    proposal_ids: tuple[str, ...]


def outcome_of(result: IngestedDocumentResult, text: str) -> ResearchLogOutcome:
    """What the pasted page was: a result, an empty result, or a failure.

    A page that parsed and had a table but no passenger line is "nothing found"; one that did
    not parse at all is a failure and stays eligible to run.
    """
    if result.arrival_rows:
        return ResearchLogOutcome.FOUND
    parsed = parse_arrivals(text)
    if parsed.rows or parsed.stated_total is not None:
        return ResearchLogOutcome.NOTHING_FOUND
    return ResearchLogOutcome.FAILED


def workable_item(conn: sqlite3.Connection, item_id: str) -> ResearchItem:
    """The item a search may work on: it exists and has not ended or been claimed."""
    item = ResearchRunRepository(conn).item(item_id)
    if item is None:
        raise ResearchItemNotFoundError(f"no research item {item_id}")
    if item.state in _ENDED:
        raise ResearchRunError(f"item {item_id} already ended as {item.state}")
    return item


def finish_item(
    conn: sqlite3.Connection,
    item: ResearchItem,
    *,
    outcome: ResearchLogOutcome,
    note: str,
    state: ResearchItemState,
) -> ResearchItem:
    """Append the outcome and move the item together; the log, not the state, is the result."""
    repository = ResearchRunRepository(conn)
    owns_transaction = not conn.in_transaction
    if owns_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        repository.record_log(
            search_key=item.search_key,
            source_id=item.source_id,
            terms=" ".join(item.surnames),
            outcome=outcome,
            note=note,
        )
        updated = repository.set_item_state(item.id, state, reason=note)
    except BaseException:
        if owns_transaction and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    if owns_transaction:
        conn.execute("COMMIT")
    return updated


def paste_results(  # noqa: PLR0913 - one corridor with its provenance in one place
    conn: sqlite3.Connection,
    item_id: str,
    text: str,
    *,
    work_dir: Path,
    document_type: str = "immigration_record",
    media_dir: Path = DEFAULT_MEDIA_DIR,
    ai_backend: str | None = None,
    model_id: str | None = None,
) -> PastedResults:
    """Read a pasted page for an item, queue its pending proposals and record the outcome."""
    if not text.strip():
        raise ResearchRunError("nothing was pasted: an empty page is not a search")
    item = workable_item(conn, item_id)

    work_dir.mkdir(parents=True, exist_ok=True)
    staged = work_dir / f"arrival-{item.id}.txt"
    staged.write_text(text, encoding="utf-8")

    intake = LocalDocumentIntake(conn, media_dir)
    result = intake.ingest_document(
        staged,
        document_type=document_type,
        subject_person_id=item.person_ids[0],
        title=f"Pasted results for {item.source_id}",
        raw_text_override=text,
        ai_backend=ai_backend,
        model_id=model_id,
    )
    outcome = outcome_of(result, text)
    warning = result.arrival_warning or (
        CUT_SHORT if possibly_short(item.source_id, len(result.arrival_rows)) else None
    )
    note = warning or "; ".join(result.arrival_reasons)

    updated = finish_item(conn, item, outcome=outcome, note=note, state=ResearchItemState.DONE)

    return PastedResults(
        item_id=item.id,
        outcome=outcome,
        state=updated.state,
        rows=result.arrival_rows,
        reasons=result.arrival_reasons,
        warning=warning,
        proposal_ids=result.proposal_ids,
    )


def confirm_item(conn: sqlite3.Connection, item_id: str) -> ResearchItem:
    """Clear an item that waited for the user's word on a person's living status.

    Only `needs_confirmation` can be confirmed: an item already running or ended is not waiting
    for anyone, and saying it is would hide a second paste or a claimed search behind a click.
    """
    repository = ResearchRunRepository(conn)
    item = repository.item(item_id)
    if item is None:
        raise ResearchItemNotFoundError(f"no research item {item_id}")
    if item.state is not ResearchItemState.NEEDS_CONFIRMATION:
        raise ResearchRunError(f"item {item_id} is {item.state}, not waiting for confirmation")
    return repository.set_item_state(
        item_id, ResearchItemState.PENDING, reason="living status confirmed by the user"
    )
