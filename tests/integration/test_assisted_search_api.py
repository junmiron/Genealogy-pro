"""The assisted-search routes: permission first, the captcha to the user, rows to review.

The session manager is replaced by a fake that returns the pages a real browser would, so these
tests check what the HTTP layer does with them: it refuses a manual source before opening
anything, relays a challenge, and turns results into pending proposals through the same intake as
a paste.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from genealogy_pro.app.assisted import ChallengeView, SearchView
from genealogy_pro.app.main import create_app
from genealogy_pro.app.routes.research_runs import get_assisted_sessions, get_research_catalog
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ResearchItemState, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.providers.country_packs import OpenRegisterSource
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import ResearchItem, ResearchRunRepository

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)

HEADER = (
    "Apellido\tNombre\tEdad\tEstado Civil\tNacionalidad\tLugar de Nacimiento\t"
    "Profesión\tFecha de Arribo\tBarco\tPuerto"
)
PASSENGER = (
    "FERREIRO\tMANUEL\t19\tS\tESPAÑOLA\tPONTEVEDRA\tJORNALERO\t1950/05/28\tCONTE GRANDE\tGENOVA"
)
ROWS = f"Arribo de inmigrantes a la Argentina\n{HEADER}\n{PASSENGER}"


@pytest.fixture()
def world(tmp_path: Path) -> tuple[Path, FastAPI, TestClient]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    app = create_app(path)
    return path, app, TestClient(app)


def a_person(conn: sqlite3.Connection) -> str:
    person = Person(
        id=new_id(IdPrefix.PERSON),
        normalized_name="ferreiro, manuel",
        given_name="Manuel",
        surname="Ferreiro",
        birth_year=1920,
        living=TriState.NO,
    )
    PersonRepository(conn).create(person, at=STAMP, reason="api fixture")
    return person.id


def an_item(
    conn: sqlite3.Connection,
    person: str,
    *,
    state: ResearchItemState = ResearchItemState.PENDING,
) -> ResearchItem:
    repository = ResearchRunRepository(conn)
    run = repository.create_run()
    return repository.add_item(
        run.id,
        source_id="ar-cemla",
        search_key="ar-cemla|manuel|ferreiro|1920-1980",
        surnames=("ferreiro",),
        person_ids=(person,),
        year_from=1920,
        year_to=1980,
        state=state,
        reason="living status unknown" if state is ResearchItemState.NEEDS_CONFIRMATION else "",
    )


def a_source(*, method: str = "assisted") -> OpenRegisterSource:
    return OpenRegisterSource(
        id="ar-cemla",
        name="CEMLA",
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
    def __init__(self, sources: Sequence[OpenRegisterSource]) -> None:
        self._sources = tuple(sources)

    def get_all_sources(self, _custom_store: object = None) -> list[OpenRegisterSource]:
        return list(self._sources)


class FakeSessions:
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


def results_view() -> SearchView:
    return SearchView(
        session_id="SESSION-1", kind="results", message="the results were read", rows=ROWS
    )


def wire(
    app: FastAPI,
    sessions: FakeSessions,
    *,
    catalog: FakeCatalog | None = None,
) -> None:
    app.dependency_overrides[get_assisted_sessions] = lambda: sessions
    app.dependency_overrides[get_research_catalog] = lambda: catalog or FakeCatalog([a_source()])


def test_a_challenge_comes_back_to_the_user(
    world: tuple[Path, FastAPI, TestClient],
) -> None:
    path, app, client = world
    with closing(connect(path)) as conn:
        item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view())
    wire(app, sessions)

    response = client.post(f"/api/research/items/{item.id}/assisted")

    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "challenge"
    assert body["session_id"] == "SESSION-1"
    assert body["challenge"]["kind"] == "image"
    assert body["challenge"]["image"] == "cG5n"
    assert body["state"] == "waiting_user"
    with closing(connect(path)) as check:
        assert ResearchRunRepository(check).item(item.id).state is ResearchItemState.WAITING_USER
    assert sessions.started[0]["method"] == "assisted"


def test_the_answer_reaches_the_session_and_rows_become_pending_proposals(
    world: tuple[Path, FastAPI, TestClient],
) -> None:
    path, app, client = world
    with closing(connect(path)) as conn:
        item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view(), results_view())
    wire(app, sessions)
    started = client.post(f"/api/research/items/{item.id}/assisted").json()

    response = client.post(
        f"/api/research/items/{item.id}/assisted/{started['session_id']}/answer",
        json={"answer": "1234"},
    )

    assert response.status_code == 200
    body = response.json()
    assert sessions.answered == [("SESSION-1", "1234")]
    assert body["pasted"]["outcome"] == "found"
    assert len(body["pasted"]["proposal_ids"]) == 1
    with closing(connect(path)) as check:
        for proposal_id in body["pasted"]["proposal_ids"]:
            row = check.execute(
                "SELECT status FROM proposed_evidence WHERE id = ?", (proposal_id,)
            ).fetchone()
            assert row["status"] == "pending", "the executor never accepts a result"
        repository = ResearchRunRepository(check)
        assert repository.item(item.id).state is ResearchItemState.DONE
        assert repository.latest_outcome(item.search_key) is not None


def test_a_manual_source_is_refused_before_a_browser_opens(
    world: tuple[Path, FastAPI, TestClient],
) -> None:
    path, app, client = world
    with closing(connect(path)) as conn:
        item = an_item(conn, a_person(conn))
    sessions = FakeSessions(challenge_view())
    wire(app, sessions, catalog=FakeCatalog([a_source(method="manual")]))

    response = client.post(f"/api/research/items/{item.id}/assisted")

    assert response.status_code == 403
    assert "terms" in response.json()["message"]
    assert sessions.started == []


def test_an_unconfirmed_person_is_not_searched(
    world: tuple[Path, FastAPI, TestClient],
) -> None:
    path, app, client = world
    with closing(connect(path)) as conn:
        item = an_item(conn, a_person(conn), state=ResearchItemState.NEEDS_CONFIRMATION)
    sessions = FakeSessions(challenge_view())
    wire(app, sessions)

    response = client.post(f"/api/research/items/{item.id}/assisted")

    assert response.status_code == 400
    assert "confirm" in response.json()["message"]
    assert sessions.started == []


def test_an_unknown_item_is_a_404(world: tuple[Path, FastAPI, TestClient]) -> None:
    _path, app, client = world
    wire(app, FakeSessions())

    assert client.post("/api/research/items/RIT-missing/assisted").status_code == 404


def test_an_empty_answer_is_refused(world: tuple[Path, FastAPI, TestClient]) -> None:
    _path, app, client = world
    wire(app, FakeSessions())

    response = client.post(
        "/api/research/items/RIT-1/assisted/SESSION-1/answer", json={"answer": ""}
    )

    assert response.status_code == 422
