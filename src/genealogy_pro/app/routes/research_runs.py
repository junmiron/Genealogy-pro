"""The research-run routes: one queue, worked a page at a time.

Every route is an adapter over code that already decides: the run is built by
:func:`genealogy_pro.research.runs.start_run`, an item waits or clears through
:func:`genealogy_pro.app.research_runs.confirm_item`, and a paste goes down the same intake
corridor an uploaded document takes. Nothing here accepts a result, and nothing here writes a
claim: the proposals a paste creates are pending, and a person still decides them in review.
"""

from __future__ import annotations

import shutil
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from genealogy_pro.app.assisted import AssistedSearchManager
from genealogy_pro.app.assisted_runs import AssistedRun, answer_item_search, start_item_search
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.research_runs import PastedResults, confirm_item, paste_results
from genealogy_pro.app.schemas import (
    AssistedAnswerRequest,
    AssistedChallengeModel,
    AssistedRunModel,
    CreateResearchRunRequest,
    PasteResearchResultsModel,
    PasteResearchResultsRequest,
    ResearchItemModel,
    ResearchLogEntryModel,
    ResearchRunCreatedModel,
    ResearchRunModel,
)
from genealogy_pro.domain.enums import ResearchItemState
from genealogy_pro.providers.country_packs import CountryPacksCatalog
from genealogy_pro.research.runs import start_run
from genealogy_pro.storage.research_runs import (
    ResearchItem,
    ResearchLogEntry,
    ResearchRun,
    ResearchRunRepository,
)

Database = Annotated[sqlite3.Connection, Depends(get_connection)]

#: The queue is read a page at a time; the design's page is 50 items.
PAGE_SIZE = 50

#: Where a pasted or searched page is staged before intake copies it into the media store.
#: Transient: the directory is removed after the request, and nothing a researcher would want is
#: kept there.
PASTE_STAGING = Path(".scratch/tmp/research-runs")


def get_assisted_sessions(request: Request) -> AssistedSearchManager:
    """The app's one session manager; one assisted search at a time is the manager's own rule."""
    return cast(AssistedSearchManager, request.app.state.assisted_sessions)


def get_research_catalog() -> CountryPacksCatalog:
    """The pack catalog, as a dependency so a test can put its own sources behind it."""
    return CountryPacksCatalog()


Sessions = Annotated[AssistedSearchManager, Depends(get_assisted_sessions)]
Catalog = Annotated[CountryPacksCatalog, Depends(get_research_catalog)]


@contextmanager
def _staging() -> Iterator[Path]:
    """A transient directory for one page, removed when the request ends."""
    work_dir = PASTE_STAGING / uuid.uuid4().hex[:10]
    try:
        yield work_dir
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        with suppress(OSError):  # another request may still be staging its own page
            PASTE_STAGING.rmdir()


def _run(run: ResearchRun) -> ResearchRunModel:
    return ResearchRunModel(id=run.id, note=run.note, created_at=run.created_at)


def _item(item: ResearchItem) -> ResearchItemModel:
    return ResearchItemModel(
        id=item.id,
        run_id=item.run_id,
        search_key=item.search_key,
        source_id=item.source_id,
        surnames=list(item.surnames),
        year_from=item.year_from,
        year_to=item.year_to,
        person_ids=list(item.person_ids),
        state=item.state.value,
        state_reason=item.state_reason,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _log_entry(entry: ResearchLogEntry) -> ResearchLogEntryModel:
    return ResearchLogEntryModel(
        id=entry.id,
        search_key=entry.search_key,
        source_id=entry.source_id,
        terms=entry.terms,
        outcome=entry.outcome.value,
        note=entry.note,
        searched_at=entry.searched_at,
    )


def _pasted(result: PastedResults) -> PasteResearchResultsModel:
    return PasteResearchResultsModel(
        item_id=result.item_id,
        outcome=result.outcome.value,
        state=result.state.value,
        rows=list(result.rows),
        reasons=list(result.reasons),
        warning=result.warning,
        proposal_ids=list(result.proposal_ids),
    )


def _assisted(result: AssistedRun) -> AssistedRunModel:
    challenge = result.challenge
    return AssistedRunModel(
        item_id=result.item_id,
        kind=result.kind,
        message=result.message,
        session_id=result.session_id,
        challenge=(
            None
            if challenge is None
            else AssistedChallengeModel(
                kind=challenge.kind, image=challenge.image, note=challenge.note
            )
        ),
        pasted=None if result.pasted is None else _pasted(result.pasted),
        state=None if result.state is None else result.state.value,
    )


def build_research_runs_router() -> APIRouter:
    router = APIRouter(prefix="/api/research", tags=["research-runs"])

    @router.post(
        "/runs",
        response_model=ResearchRunCreatedModel,
        status_code=status.HTTP_201_CREATED,
        summary="Build a run's queue from the chosen people",
    )
    def create_run(payload: CreateResearchRunRequest, conn: Database) -> ResearchRunCreatedModel:
        """Plan the queue and write it, with a skipped person's reason beside their item."""
        try:
            run, items = start_run(
                conn,
                payload.person_ids,
                note=payload.note,
                reference_year=payload.reference_year,
                force=payload.force,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return ResearchRunCreatedModel(run=_run(run), items=[_item(item) for item in items])

    @router.get(
        "/runs/{run_id}/items",
        response_model=list[ResearchItemModel],
        summary="Read one page of a run's queue",
    )
    def list_items(
        run_id: str,
        conn: Database,
        state: Annotated[ResearchItemState | None, Query(description="filter by state")] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = PAGE_SIZE,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[ResearchItemModel]:
        """The queue in the order it was built, one page at a time."""
        repository = ResearchRunRepository(conn)
        if repository.run(run_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"no research run {run_id}"
            )
        page = repository.items(run_id, state=state, limit=limit, offset=offset)
        return [_item(item) for item in page]

    @router.post(
        "/items/{item_id}/confirm",
        response_model=ResearchItemModel,
        summary="Confirm a person's living status so their search may run",
    )
    def confirm(item_id: str, conn: Database) -> ResearchItemModel:
        """Clear one waiting item; the user's word is what allows the search."""
        return _item(confirm_item(conn, item_id))

    @router.post(
        "/items/{item_id}/paste",
        response_model=PasteResearchResultsModel,
        summary="Read a pasted results page for one item",
    )
    def paste(
        item_id: str, payload: PasteResearchResultsRequest, conn: Database
    ) -> PasteResearchResultsModel:
        """Queue the page's pending proposals and record the search's one outcome."""
        with _staging() as work_dir:
            result = paste_results(
                conn,
                item_id,
                payload.text,
                work_dir=work_dir,
                document_type=payload.document_type,
                ai_backend=payload.ai_backend,
                model_id=payload.model_id,
            )
        return _pasted(result)

    @router.get(
        "/log",
        response_model=list[ResearchLogEntryModel],
        summary="Read every recorded outcome for one search",
    )
    def read_log(
        conn: Database,
        search_key: str = Query(min_length=1, description="the item's search key"),
    ) -> list[ResearchLogEntryModel]:
        """The log of one search, oldest first: a re-run adds an entry and keeps the old ones."""
        return [_log_entry(entry) for entry in ResearchRunRepository(conn).log_entries(search_key)]

    @router.post(
        "/items/{item_id}/assisted",
        response_model=AssistedRunModel,
        summary="Open the source's page for one item",
    )
    def start_assisted(
        item_id: str,
        conn: Database,
        sessions: Sessions,
        catalog: Catalog,
        headless: Annotated[bool, Query()] = True,
    ) -> AssistedRunModel:
        """Start one search where the access profile permits it; a captcha returns to the user."""
        with _staging() as work_dir:
            result = start_item_search(
                conn,
                sessions,
                item_id,
                catalog=catalog,
                headless=headless,
                work_dir=work_dir,
            )
        return _assisted(result)

    @router.post(
        "/items/{item_id}/assisted/{session_id}/answer",
        response_model=AssistedRunModel,
        summary="Enter the user's captcha answer into the open session",
    )
    def answer_assisted(
        item_id: str,
        session_id: str,
        payload: AssistedAnswerRequest,
        conn: Database,
        sessions: Sessions,
    ) -> AssistedRunModel:
        """Type the answer into the same browser session and read the page that follows."""
        with _staging() as work_dir:
            result = answer_item_search(
                conn,
                sessions,
                item_id,
                session_id,
                payload.answer,
                work_dir=work_dir,
            )
        return _assisted(result)

    return router
