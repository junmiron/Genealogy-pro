"""The queue: deterministic, de-duplicated across people, and fitted to a source's record types."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.providers.country_packs import OpenRegisterSource
from genealogy_pro.research.runs import (
    ARRIVAL_SPAN_YEARS,
    answers,
    plan_run,
    search_key,
    start_run,
    year_window,
)
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import ResearchRunRepository


class FakeCatalog:
    """The catalog's read interface, with exactly the sources a test names."""

    def __init__(self, sources: Sequence[OpenRegisterSource]) -> None:
        self._sources = tuple(sources)

    def get_all_sources(self, _custom_store: object = None) -> list[OpenRegisterSource]:
        return list(self._sources)


def a_source(
    source_id: str,
    record_types: tuple[str, ...],
    *,
    country: str = "AR",
    tier: int = 1,
) -> OpenRegisterSource:
    return OpenRegisterSource(
        id=source_id,
        name=source_id,
        country=country,
        category="general",
        base_url="https://example.test/",
        search_url_template="https://example.test/?n={surname}",
        description="",
        tier=tier,
        record_types=record_types,
    )


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "runs.db"
    init_database(db)
    connection = connect(db)
    try:
        yield connection
    finally:
        connection.close()


def a_person(  # noqa: PLR0913 - one fixture naming every person field a test varies
    conn: sqlite3.Connection,
    *,
    given: str = "Aurora",
    surname: str = "Outeiro",
    birth: int | None = 1884,
    death: int | None = None,
    living: TriState = TriState.UNKNOWN,
) -> str:
    return (
        PersonRepository(conn)
        .create(
            Person(
                id=new_id(IdPrefix.PERSON),
                normalized_name=f"{surname}, {given}".lower(),
                given_name=given,
                surname=surname,
                birth_year=birth,
                death_year=death,
                living=living,
            ),
            reason="fixture",
        )
        .entity_id
    )


def test_the_same_data_builds_the_same_queue() -> None:
    # Pure key building is the deterministic core; the plan repeats it in source order.
    first = search_key(
        source_id="ar-birth",
        given_name="José",
        surnames=("miron", "mirón"),
        year_from=None,
        year_to=None,
    )
    second = search_key(
        source_id="ar-birth",
        given_name="JOSE",
        surnames=("MIRON",),
        year_from=None,
        year_to=None,
    )
    assert first == second
    assert "|*" in first, "an empty window is a stated term, not an omission"


def test_a_record_type_answers_a_gap_by_keyword() -> None:
    assert answers("civil_birth", "birth")
    assert answers("parish_baptism", "birth")
    assert not answers("immigration_record", "birth")
    assert answers("civil_death", "death")
    assert answers("newspapers", "parents") is False


def test_two_people_with_the_same_search_share_one_item(conn: sqlite3.Connection) -> None:
    first = a_person(conn, given="Aurora")
    second = a_person(conn, given="Aurora")
    catalog = FakeCatalog([a_source("ar-birth", ("civil_birth",))])

    plan = plan_run(conn, [first, second], catalog=catalog, reference_year=2026)

    birth_items = [item for item in plan.items if item.source_id == "ar-birth"]
    assert len(birth_items) == 1
    assert birth_items[0].person_ids == tuple(sorted((first, second)))
    keys = [item.search_key for item in plan.items]
    assert len(keys) == len(set(keys))


def test_the_queue_order_is_stable_and_gap_first(conn: sqlite3.Connection) -> None:
    person = a_person(conn, birth=None, death=None)
    catalog = FakeCatalog(
        [
            a_source("zz-birth", ("civil_birth",), tier=2),
            a_source("aa-birth", ("civil_birth",), tier=1),
        ]
    )
    first = plan_run(conn, [person], catalog=catalog, reference_year=2026)
    second = plan_run(conn, [person], catalog=catalog, reference_year=2026)
    assert first.items == second.items
    assert [item.source_id for item in first.items] == ["aa-birth", "zz-birth"]


def test_a_living_person_is_skipped_with_the_reason(conn: sqlite3.Connection) -> None:
    person = a_person(conn, living=TriState.YES)
    plan = plan_run(
        conn,
        [person],
        catalog=FakeCatalog([a_source("ar-birth", ("civil_birth",))]),
        reference_year=2026,
    )
    assert plan.items == ()
    assert plan.skipped[0][0] == person
    assert plan.skipped[0][1].startswith("living:")


def test_an_unknown_status_waits_for_the_user(conn: sqlite3.Connection) -> None:
    person = a_person(conn, birth=None, death=None, living=TriState.UNKNOWN)
    plan = plan_run(
        conn,
        [person],
        catalog=FakeCatalog([a_source("ar-birth", ("civil_birth",))]),
        reference_year=2026,
    )
    assert plan.items, "the gaps are still queued, waiting"
    assert all(item.state is ResearchItemState.NEEDS_CONFIRMATION for item in plan.items)
    assert all(item.reason.startswith("living status unknown") for item in plan.items)


def test_a_finished_search_is_not_queued_again_unless_asked(conn: sqlite3.Connection) -> None:
    person = a_person(conn)
    catalog = FakeCatalog([a_source("ar-birth", ("civil_birth",))])
    planned = plan_run(conn, [person], catalog=catalog, reference_year=2026)
    assert planned.items
    key = planned.items[0].search_key

    ResearchRunRepository(conn).record_log(
        search_key=key,
        source_id="ar-birth",
        terms="OUTEIRO",
        outcome=ResearchLogOutcome.NOTHING_FOUND,
    )

    assert plan_run(conn, [person], catalog=catalog, reference_year=2026).items == ()
    assert plan_run(conn, [person], catalog=catalog, reference_year=2026, force=True).items


def test_an_arrival_window_spans_birth_to_sixty_years_or_death() -> None:
    arrival = a_source("ar-imm", ("immigration_record",))
    assert year_window(1884, None, arrival) == (1884, 1884 + ARRIVAL_SPAN_YEARS)
    assert year_window(1884, 1920, arrival) == (1884, 1920)
    assert year_window(None, None, arrival) == (None, None)
    assert year_window(1884, None, a_source("ar-birth", ("civil_birth",))) == (None, None)


def test_start_run_writes_the_queue_and_the_skips(conn: sqlite3.Connection) -> None:
    living = a_person(conn, given="Living", living=TriState.YES)
    searched = a_person(conn, given="Searched")
    run, written = start_run(
        conn,
        [living, searched],
        catalog=FakeCatalog([a_source("ar-birth", ("civil_birth",))]),
        reference_year=2026,
    )

    stored = ResearchRunRepository(conn).items(run.id)
    skipped = [item for item in stored if item.state is ResearchItemState.SKIPPED]
    assert len(skipped) == 1
    assert skipped[0].person_ids == (living,)
    assert skipped[0].state_reason.startswith("living:")
    assert written == stored
