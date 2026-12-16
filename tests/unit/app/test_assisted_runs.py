"""The assisted executor: permission first, the user's captcha, and rows into the same corridor.

No browser is opened here. A fake session returns the pages a real one would, which is what lets
these tests check the rules around it: a manual source never starts, an unconfirmed person is
never searched, and every proposal the executor can produce is pending.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from genealogy_pro.app.assisted import (
    AssistedSearchError,
    ChallengeView,
    SearchView,
    SourceNotPermitted,
)
from genealogy_pro.app.assisted_runs import answer_item_search, start_item_search
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.providers.country_packs import OpenRegisterSource
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import (
    ResearchItem,
    ResearchItemNotFoundError,
    ResearchRunError,
    ResearchRunRepository,
)

HEADER = (
    "Apellido\tNombre\tEdad\tEstado Civil\tNacionalidad\tLugar de Nacimiento\t"
    "Profesión\tFecha de Arribo\tBarco\tPuerto"
)
PASSENGER = (
    "FERREIRO\tMANUEL\t19\tS\tESPAÑOLA\tPONTEVEDRA\tJORNALERO\t1950/05/28\tCONTE GRANDE\tGENOVA"
)
#: What the recipe emits: the table alone, with no page sentence to take a destination from.
ROWS = f"{HEADER}\n{PASSENGER}"
#: The same table on a page that says where the ship was going.
ROWS_WITH_HEADING = f"Arribo de inmigrantes a la Argentina\n{ROWS}"


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "assisted.db"
    init_database(db)
    connection = connect(db)
    try:
        yield connection
    finally:
        connection.close()


def a_person(conn: sqlite3.Connection) -> str:
    person = Person(
        id=new_id(IdPrefix.PERSON),
        normalized_name="ferreiro, manuel",
        given_name="Manuel",
        surname="Ferreiro",
        birth_year=1920,
        living=TriState.NO,
    )
    PersonRepository(conn).create(person, reason="fixture")
    return person.id


def an_item(
    conn: sqlite3.Connection,
    person: str,
    *,
    source_id: str = "ar-cemla",
    state: ResearchItemState = ResearchItemState.PENDING,
) -> ResearchItem:
    repository = ResearchRunRepository(conn)
    run = repository.create_run()
    return repository.add_item(
        run.id,
        source_id=source_id,
        search_key=f"{source_id}|manuel|ferreiro|1920-1980",
        surnames=("ferreiro",),
        person_ids=(person,),
        year_from=1920,
        year_to=1980,
        state=state,
        reason="living status unknown" if state is ResearchItemState.NEEDS_CONFIRMATION else "",
    )


def a_source(source_id: str = "ar-cemla", *, method: str = "assisted") -> OpenRegisterSource:
    return OpenRegisterSource(
        id=source_id,
        name=f"source {source_id}",
        country="AR",
        category="immigration",
        base_url="https://example.test/",
        search_url_template="https://example.test/?n={surname}",
        description="",
        tier=1,
        record_types=("immigration_record",),
        access_method=method,
        access_reason=(
            "a captcha (image_captcha) has to be solved by the user"
            if method == "assisted"
            else "the terms have not been read"
        ),
    )


class FakeCatalog:
    """The catalog's read interface, with exactly the sources a test names."""

    def __init__(self, sources: Sequence[OpenRegisterSource]) -> None:
        self._sources = tuple(sources)

    def get_all_sources(self, _custom_store: object = None) -> list[OpenRegisterSource]:
        return list(self._sources)


class FakeSessions:
    """The manager's two steps, returning the pages a real browser would, in order."""

    def __init__(self, *views: SearchView) -> None:
        self.views = list(views)
        self.started: list[dict[str, object]] = []
        self.answered: list[tuple[str, str]] = []

    def start(
        self, recipe: object, query: object, *, method: str, headless: bool = True
    ) -> SearchView:
        self.started.append(
            {"recipe": recipe, "query": query, "method": method, "headless": headless}
        )
        return self.views.pop(0)

    def answer(self, session_id: str, answer: str) -> SearchView:
        self.answered.append((session_id, answer))
        return self.views.pop(0)


def challenge_view() -> SearchView:
    return SearchView(
        session_id="SESSION-1",
        kind="challenge",
        message="the source asks for a captcha",
        challenge=ChallengeView(
            kind="image", image="cG5n", note="the image captcha guards the search"
        ),
    )


def results_view(rows: str = ROWS_WITH_HEADING) -> SearchView:
    return SearchView(
        session_id="SESSION-1", kind="results", message="the results were read", rows=rows
    )


def empty_view() -> SearchView:
    return SearchView(
        session_id="SESSION-1",
        kind="no_results",
        message="the source found nothing for this search",
    )


def blocked_view() -> SearchView:
    return SearchView(
        session_id="SESSION-1",
        kind="blocked",
        message="the source refused the browser; the item stays manual",
    )


def weird_view() -> SearchView:
    return SearchView(
        session_id="SESSION-1",
        kind="unrecognized",
        message="the page was not recognized: a failure, not an empty result",
    )


def test_a_manual_source_never_opens_a_search(conn: sqlite3.Connection, tmp_path: Path) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view())

    with pytest.raises(SourceNotPermitted, match="terms"):
        start_item_search(
            conn,
            sessions,
            item.id,
            catalog=FakeCatalog([a_source(method="manual")]),
            work_dir=tmp_path / "stage",
        )

    assert sessions.started == []


def test_a_person_waiting_for_confirmation_is_not_searched(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn), state=ResearchItemState.NEEDS_CONFIRMATION)
    sessions = FakeSessions(challenge_view())

    with pytest.raises(ResearchRunError, match="confirm"):
        start_item_search(
            conn,
            sessions,
            item.id,
            catalog=FakeCatalog([a_source()]),
            work_dir=tmp_path / "stage",
        )

    assert sessions.started == []


def test_a_source_without_a_recipe_stays_manual(conn: sqlite3.Connection, tmp_path: Path) -> None:
    item = an_item(conn, a_person(conn), source_id="ar-other")
    sessions = FakeSessions(challenge_view())

    with pytest.raises(AssistedSearchError, match="no recipe"):
        start_item_search(
            conn,
            sessions,
            item.id,
            catalog=FakeCatalog([a_source("ar-other")]),
            work_dir=tmp_path / "stage",
        )

    assert sessions.started == []


def test_a_challenge_is_relayed_and_the_item_waits(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view())

    result = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
    )

    assert result.kind == "challenge"
    assert result.session_id == "SESSION-1"
    assert result.challenge is not None and result.challenge.image == "cG5n"
    assert ResearchRunRepository(conn).item(item.id).state is ResearchItemState.WAITING_USER

    started = sessions.started[0]
    query = started["query"]
    assert started["method"] == "assisted"
    assert started["recipe"].source_id == "cemla"
    assert query.surname == "ferreiro"
    assert query.given_name == "Manuel"
    assert (query.date_from, query.date_to) == ("1920", "1980")


def test_the_answer_goes_to_the_same_session_and_finishes_the_search(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view(), results_view())
    started = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
    )

    done = answer_item_search(
        conn,
        sessions,
        item.id,
        started.session_id or "",
        "1234",
        work_dir=tmp_path / "stage",
    )

    assert sessions.answered == [("SESSION-1", "1234")]
    assert done.kind == "results"
    assert done.pasted is not None
    assert len(done.pasted.proposal_ids) == 1


def test_results_become_pending_proposals_and_one_log_entry(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(results_view())

    result = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
        media_dir=tmp_path / "media",
    )

    assert result.pasted is not None
    assert result.pasted.outcome is ResearchLogOutcome.FOUND
    assert len(result.pasted.proposal_ids) == 1
    for proposal_id in result.pasted.proposal_ids:
        row = conn.execute(
            "SELECT status FROM proposed_evidence WHERE id = ?", (proposal_id,)
        ).fetchone()
        assert row["status"] == "pending", "the executor never accepts a result"
    repository = ResearchRunRepository(conn)
    assert repository.item(item.id).state is ResearchItemState.DONE
    assert repository.latest_outcome(item.search_key) is ResearchLogOutcome.FOUND


def test_rows_without_a_destination_queue_nothing_and_say_why(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(results_view(ROWS))

    result = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
        media_dir=tmp_path / "media",
    )

    assert result.pasted is not None
    assert len(result.pasted.rows) == 1, "the row is still shown to the user"
    assert result.pasted.proposal_ids == ()
    assert any("destination" in reason for reason in result.pasted.reasons)
    repository = ResearchRunRepository(conn)
    assert repository.latest_outcome(item.search_key) is ResearchLogOutcome.FOUND
    assert repository.item(item.id).state is ResearchItemState.DONE


def test_a_no_results_page_is_an_answer_not_a_failure(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(empty_view())

    result = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
    )

    repository = ResearchRunRepository(conn)
    assert result.state is ResearchItemState.DONE
    assert repository.latest_outcome(item.search_key) is ResearchLogOutcome.NOTHING_FOUND
    assert repository.is_finished(item.search_key) is True


@pytest.mark.parametrize("view", [blocked_view(), weird_view()])
def test_a_blocked_or_unrecognized_page_is_a_failure(
    conn: sqlite3.Connection, tmp_path: Path, view: SearchView
) -> None:
    item = an_item(conn, a_person(conn))
    sessions = FakeSessions(view)

    result = start_item_search(
        conn,
        sessions,
        item.id,
        catalog=FakeCatalog([a_source()]),
        work_dir=tmp_path / "stage",
    )

    repository = ResearchRunRepository(conn)
    assert result.state is ResearchItemState.WAITING_USER
    assert repository.latest_outcome(item.search_key) is ResearchLogOutcome.FAILED
    assert repository.is_finished(item.search_key) is False, "a failure stays eligible"


def test_an_unknown_item_is_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    sessions = FakeSessions()

    with pytest.raises(ResearchItemNotFoundError):
        start_item_search(
            conn,
            sessions,
            "RIT-missing",
            catalog=FakeCatalog([a_source()]),
            work_dir=tmp_path / "stage",
        )

    assert sessions.started == []
