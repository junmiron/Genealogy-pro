"""The assisted executor for research items: drive the source's own page, keep the user in charge.

The browser decides nothing. The access profile says whether a search may run in the app, the
recipe only fills and reads the source's page, and every result goes down the same intake corridor
as a paste. What this executor can produce is one log entry and pending proposals - never an
accepted fact, and never a search for a person whose living status is still unknown.

Two steps, because a captcha needs the user between them: :func:`start_item_search` opens the
session (or finishes the search when no challenge stands in the way), and
:func:`answer_item_search` types the user's answer into the same session and finishes it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from genealogy_pro.app.assisted import (
    AssistedSearchError,
    ChallengeView,
    SearchView,
    SourceNotPermitted,
)
from genealogy_pro.app.document_intake import DEFAULT_MEDIA_DIR
from genealogy_pro.app.research_runs import (
    PastedResults,
    finish_item,
    paste_results,
    workable_item,
)
from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome
from genealogy_pro.providers.browser import ASSISTED_METHOD
from genealogy_pro.providers.country_packs import CountryPacksCatalog, OpenRegisterSource
from genealogy_pro.providers.custom import CustomSourceStore
from genealogy_pro.providers.recipes import recipe_for
from genealogy_pro.providers.recipes.base import PageKind, Recipe, SearchQuery
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import (
    ResearchItem,
    ResearchRunError,
    ResearchRunRepository,
)


class Sessions(Protocol):
    """The part of :class:`genealogy_pro.app.assisted.AssistedSearchManager` this executor uses."""

    def start(
        self, recipe: Recipe, query: SearchQuery, *, method: str, headless: bool = True
    ) -> SearchView: ...

    def answer(self, session_id: str, answer: str) -> SearchView: ...


@dataclass(frozen=True, slots=True)
class AssistedRun:
    """One step's result as the screen reads it: the page, the challenge, or what was recorded."""

    item_id: str
    kind: PageKind
    message: str
    session_id: str | None = None
    challenge: ChallengeView | None = None
    pasted: PastedResults | None = None
    state: ResearchItemState | None = None


def find_source(
    conn: sqlite3.Connection,
    source_id: str,
    catalog: CountryPacksCatalog | None,
    custom_store: CustomSourceStore | None,
) -> OpenRegisterSource:
    """The catalog entry an item names, with the access decision already derived on it."""
    sources = (catalog or CountryPacksCatalog()).get_all_sources(
        custom_store or CustomSourceStore(conn)
    )
    for source in sources:
        if source.id == source_id:
            return source
    raise AssistedSearchError(f"no source {source_id} in the catalog")


def start_item_search(  # noqa: PLR0913 - the session, the item and where its media go
    conn: sqlite3.Connection,
    sessions: Sessions,
    item_id: str,
    *,
    catalog: CountryPacksCatalog | None = None,
    custom_store: CustomSourceStore | None = None,
    headless: bool = True,
    work_dir: Path,
    media_dir: Path = DEFAULT_MEDIA_DIR,
) -> AssistedRun:
    """Open the source's page for one item and read what it shows."""
    item = workable_item(conn, item_id)
    if item.state is ResearchItemState.NEEDS_CONFIRMATION:
        raise ResearchRunError(
            "living status unknown: confirm the item before sending the name to an external site"
        )
    source = find_source(conn, item.source_id, catalog, custom_store)
    if source.access_method != ASSISTED_METHOD:
        raise SourceNotPermitted(f"{source.id}: {source.access_reason}")
    recipe = recipe_for(source.id)
    if recipe is None:
        raise AssistedSearchError(f"no recipe for {source.id}; the item stays manual")

    person = PersonRepository(conn).get(item.person_ids[0]) if item.person_ids else None
    query = SearchQuery(
        surname=item.surnames[0] if item.surnames else "",
        given_name=person.given_name if person is not None and person.given_name else "",
        date_from=str(item.year_from) if item.year_from is not None else "",
        date_to=str(item.year_to) if item.year_to is not None else "",
    )
    view = sessions.start(recipe, query, method=source.access_method, headless=headless)
    return _after(conn, item, view, work_dir=work_dir, media_dir=media_dir)


def answer_item_search(  # noqa: PLR0913 - the session, the item and where its media go
    conn: sqlite3.Connection,
    sessions: Sessions,
    item_id: str,
    session_id: str,
    answer: str,
    *,
    work_dir: Path,
    media_dir: Path = DEFAULT_MEDIA_DIR,
) -> AssistedRun:
    """Type the user's captcha answer into the open session and read the page that follows."""
    item = workable_item(conn, item_id)
    view = sessions.answer(session_id, answer)
    return _after(conn, item, view, work_dir=work_dir, media_dir=media_dir)


def _after(
    conn: sqlite3.Connection,
    item: ResearchItem,
    view: SearchView,
    *,
    work_dir: Path,
    media_dir: Path,
) -> AssistedRun:
    """Record what one page was: results read, an empty page answered, anything else failed."""
    if view.kind == "results":
        pasted = paste_results(conn, item.id, view.rows, work_dir=work_dir, media_dir=media_dir)
        return AssistedRun(
            item_id=item.id,
            kind=view.kind,
            message=view.message,
            pasted=pasted,
            state=pasted.state,
        )
    if view.kind == "no_results":
        updated = finish_item(
            conn,
            item,
            outcome=ResearchLogOutcome.NOTHING_FOUND,
            note=view.message,
            state=ResearchItemState.DONE,
        )
        return AssistedRun(
            item_id=item.id, kind=view.kind, message=view.message, state=updated.state
        )
    if view.kind == "challenge":
        updated = ResearchRunRepository(conn).set_item_state(
            item.id, ResearchItemState.WAITING_USER, reason=view.message
        )
        return AssistedRun(
            item_id=item.id,
            kind=view.kind,
            message=view.message,
            session_id=view.session_id,
            challenge=view.challenge,
            state=updated.state,
        )
    # blocked or unrecognized: a failure, never an empty result, and the paste box is the way on.
    updated = finish_item(
        conn,
        item,
        outcome=ResearchLogOutcome.FAILED,
        note=view.message,
        state=ResearchItemState.WAITING_USER,
    )
    return AssistedRun(item_id=item.id, kind=view.kind, message=view.message, state=updated.state)
