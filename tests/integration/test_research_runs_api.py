"""The research-run API: the queue as the browser works it.

These tests are not about JSON shape. They check that the HTTP layer reaches the same code the
CLI and the unit tests do: a run is the planned queue, a confirmation is the user's word and
nothing else, and a paste goes down the intake corridor and leaves only pending proposals. Every
assertion about what was written ends in the database, read through a second connection the way
another process would read it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ResearchItemState, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import ResearchRunRepository

STAMP = datetime(2026, 10, 31, 9, 0, tzinfo=UTC)
ABSENT_PERSON = "PER-00000000-0000-0000-0000-000000000000"
ABSENT_ITEM = "RIT-00000000-0000-0000-0000-000000000000"

TABLE = (
    "Arribo de Inmigrantes\n"
    "Acceda a consultar on-line la base de datos más completa sobre arribos de "
    "inmigrantes a la Argentina\n"
    "Apellido\tNombre\tEdad\tEstado Civil\tNacionalidad\tLugar de Nacimiento\t"
    "Profesión\tFecha de Arribo\tBarco\tPuerto\t\n"
    "FERREIRO\tMANUEL\t19\tS\tESPAÑOLA\tPONTEVEDRA\tJORNALERO\t1950/05/28\tCONTE GRANDE\tGENOVA\t\n"
    "OTERO\tAURORA\t22\tS\tESPAÑOLA\tLUGO\tAMA DE CASA\t1950/05/28\tCONTE GRANDE\tGENOVA\t\n"
    "Se obtuvieron 2 resultados - Mostrando de 1 a 2\n"
)


@pytest.fixture()
def world(tmp_path: Path) -> tuple[Path, TestClient]:
    """One database file and the app built over it, so seeding and the API share the file."""
    path = tmp_path / "genealogy.db"
    init_database(path)
    return path, TestClient(create_app(path))


def a_person(  # noqa: PLR0913 - one fixture naming every person field a test varies
    conn: sqlite3.Connection,
    *,
    given: str = "Manuel",
    surname: str = "Ferreiro",
    birth: int | None = 1920,
    death: int | None = None,
    living: TriState = TriState.NO,
) -> str:
    person = Person(
        id=new_id(IdPrefix.PERSON),
        normalized_name=f"{surname.lower()}, {given.lower()}",
        given_name=given,
        surname=surname,
        birth_year=birth,
        death_year=death,
        living=living,
    )
    PersonRepository(conn).create(person, at=STAMP, reason="api fixture")
    return person.id


def a_run_with_items(
    conn: sqlite3.Connection,
    *,
    count: int = 3,
    state: ResearchItemState = ResearchItemState.PENDING,
    person_ids: tuple[str, ...] = ("PER-1",),
) -> tuple[str, list[str]]:
    repository = ResearchRunRepository(conn)
    run = repository.create_run()
    ids = [
        repository.add_item(
            run.id,
            source_id=f"source-{number}",
            search_key=f"source-{number}|miron|*",
            surnames=("miron",),
            person_ids=person_ids,
            state=state,
            reason="living status unknown" if state is ResearchItemState.NEEDS_CONFIRMATION else "",
        ).id
        for number in range(count)
    ]
    return run.id, ids


# ------------------------------------------------------------------------------------ create


def test_a_run_is_the_planned_queue_and_names_who_was_skipped(
    world: tuple[Path, TestClient],
) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        deceased = a_person(conn, given="Aurora", surname="Outeiro", birth=1920, death=1950)
        # Born recently with no death record: the living rule says yes, so no search is made.
        possibly_living = a_person(
            conn, given="Nina", surname="Outeiro", birth=2000, living=TriState.UNKNOWN
        )

    response = client.post(
        "/api/research/runs",
        json={"person_ids": [deceased, possibly_living], "note": "first pass"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["run"]["note"] == "first pass"
    assert body["run"]["id"].startswith("RUN-")
    items = body["items"]
    skipped = [item for item in items if item["state"] == "skipped"]
    assert len(skipped) == 1
    assert skipped[0]["person_ids"] == [possibly_living]
    assert skipped[0]["source_id"] == "skipped"
    assert "living" in skipped[0]["state_reason"]
    queued = [item for item in items if item["state"] != "skipped"]
    assert queued, "a person with gaps and open sources queues at least one search"
    assert all(item["run_id"] == body["run"]["id"] for item in items)
    assert all(item["person_ids"] == [deceased] for item in queued)

    with closing(connect(path)) as check:
        stored = ResearchRunRepository(check).items(body["run"]["id"])
        assert len(stored) == len(items)


def test_a_run_for_an_unknown_person_is_a_404(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    response = client.post("/api/research/runs", json={"person_ids": [ABSENT_PERSON]})

    assert response.status_code == 404
    assert "persona" in response.json()["detail"].lower()


def test_a_run_needs_at_least_one_person(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    assert client.post("/api/research/runs", json={"person_ids": []}).status_code == 422


# -------------------------------------------------------------------------------------- list


def test_the_queue_is_read_a_page_at_a_time_in_the_order_it_was_built(
    world: tuple[Path, TestClient],
) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        run_id, ids = a_run_with_items(conn, count=3)

    first = client.get(f"/api/research/runs/{run_id}/items", params={"limit": 2})
    second = client.get(f"/api/research/runs/{run_id}/items", params={"limit": 2, "offset": 2})

    assert first.status_code == 200
    assert [item["id"] for item in first.json()] == ids[:2]
    assert [item["id"] for item in second.json()] == ids[2:]
    assert first.json()[0]["surnames"] == ["miron"]


def test_the_queue_can_be_filtered_to_one_state(world: tuple[Path, TestClient]) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        run_id, ids = a_run_with_items(conn, count=2)
        repository = ResearchRunRepository(conn)
        repository.set_item_state(ids[0], ResearchItemState.NEEDS_CONFIRMATION, "unknown")

    waiting = client.get(
        f"/api/research/runs/{run_id}/items",
        params={"state": "needs_confirmation"},
    ).json()

    assert [item["id"] for item in waiting] == [ids[0]]


def test_an_unknown_run_is_a_404(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    response = client.get("/api/research/runs/RUN-absent/items")

    assert response.status_code == 404


# ----------------------------------------------------------------------------------- confirm


def test_confirming_clears_a_waiting_item_once(world: tuple[Path, TestClient]) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        _run_id, ids = a_run_with_items(conn, count=1, state=ResearchItemState.NEEDS_CONFIRMATION)

    confirmed = client.post(f"/api/research/items/{ids[0]}/confirm")
    again = client.post(f"/api/research/items/{ids[0]}/confirm")

    assert confirmed.status_code == 200
    assert confirmed.json()["state"] == "pending"
    assert "confirmed" in confirmed.json()["state_reason"]
    assert again.status_code == 400, "a cleared item is not waiting for a second word"


def test_confirming_a_missing_item_is_a_404(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    assert client.post(f"/api/research/items/{ABSENT_ITEM}/confirm").status_code == 404


# -------------------------------------------------------------------------------------- paste


def test_a_pasted_page_queues_pending_proposals_and_records_one_outcome(
    world: tuple[Path, TestClient],
) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        person = a_person(conn)
        repository = ResearchRunRepository(conn)
        run = repository.create_run()
        item = repository.add_item(
            run.id,
            source_id="ar-cemla",
            search_key="ar-cemla|manuel|ferreiro|1920-1980",
            surnames=("ferreiro",),
            person_ids=(person,),
            year_from=1920,
            year_to=1980,
        )

    response = client.post(
        f"/api/research/items/{item.id}/paste",
        json={"text": TABLE, "ai_backend": "none"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "found"
    assert body["state"] == "done"
    assert len(body["rows"]) == 2, "every candidate row is returned, matched or not"
    assert len(body["proposal_ids"]) == 1, "only the row naming the item's person is queued"

    with closing(connect(path)) as check:
        repository = ResearchRunRepository(check)
        assert repository.item(item.id).state is ResearchItemState.DONE
        assert repository.latest_outcome(item.search_key) is not None
        for proposal_id in body["proposal_ids"]:
            row = check.execute(
                "SELECT status FROM proposed_evidence WHERE id = ?", (proposal_id,)
            ).fetchone()
            assert row["status"] == "pending", "a run never accepts a result"

    log = client.get("/api/research/log", params={"search_key": item.search_key}).json()
    assert len(log) == 1
    assert log[0]["outcome"] == "found"
    assert log[0]["source_id"] == "ar-cemla"


def test_pasting_into_a_missing_or_ended_item_is_refused(world: tuple[Path, TestClient]) -> None:
    path, client = world
    with closing(connect(path)) as conn:
        repository = ResearchRunRepository(conn)
        run = repository.create_run()
        ended = repository.add_item(
            run.id,
            source_id="ar-cemla",
            search_key="ar-cemla|manuel|ferreiro|*",
            surnames=("ferreiro",),
            person_ids=("PER-1",),
            state=ResearchItemState.DONE,
        )

    missing = client.post(f"/api/research/items/{ABSENT_ITEM}/paste", json={"text": TABLE})
    done = client.post(f"/api/research/items/{ended.id}/paste", json={"text": TABLE})

    assert missing.status_code == 404
    assert done.status_code == 400
    assert "already ended" in done.json()["message"]


def test_an_empty_paste_is_refused_before_anything_is_read(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    response = client.post(f"/api/research/items/{ABSENT_ITEM}/paste", json={"text": ""})

    assert response.status_code == 422


# ---------------------------------------------------------------------------------------- log


def test_the_log_of_an_unsearched_key_is_empty(world: tuple[Path, TestClient]) -> None:
    _path, client = world

    response = client.get("/api/research/log", params={"search_key": "never|searched|*"})

    assert response.status_code == 200
    assert response.json() == []
