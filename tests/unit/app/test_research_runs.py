"""A pasted page on a research item: pending proposals only, every candidate returned."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.app.research_runs import CUT_SHORT, paste_results, possibly_short
from genealogy_pro.domain.entities import Person
from genealogy_pro.domain.enums import ResearchItemState, ResearchLogOutcome, TriState
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import PersonRepository
from genealogy_pro.storage.research_runs import ResearchRunError, ResearchRunRepository

TABLE = (
    "Arribo de Inmigrantes\n"
    "Acceda a consultar on-line la base de datos más completa sobre arribos de "
    "inmigrantes a la Argentina\n"
    "Filtrar resultados: \n"
    "Apellido\tNombre\tEdad\tEstado Civil\tNacionalidad\tLugar de Nacimiento\t"
    "Profesión\tFecha de Arribo\tBarco\tPuerto\t\n"
    "FERREIRO\tMANUEL\t19\tS\tESPAÑOLA\tPONTEVEDRA\tJORNALERO\t1950/05/28\tCONTE GRANDE\tGENOVA\t\n"
    "OTERO\tAURORA\t22\tS\tESPAÑOLA\tLUGO\tAMA DE CASA\t1950/05/28\tCONTE GRANDE\tGENOVA\t\n"
    "Se obtuvieron 2 resultados - Mostrando de 1 a 2\n"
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


def a_person(conn: sqlite3.Connection) -> str:
    return (
        PersonRepository(conn)
        .create(
            Person(
                id=new_id(IdPrefix.PERSON),
                normalized_name="ferreiro, manuel",
                given_name="Manuel",
                surname="Ferreiro",
                birth_year=1920,
                living=TriState.NO,
            ),
            reason="fixture",
        )
        .entity_id
    )


def an_item(conn: sqlite3.Connection, person: str):
    repository = ResearchRunRepository(conn)
    run = repository.create_run()
    return repository.add_item(
        run.id,
        source_id="ar-cemla",
        search_key="ar-cemla|aurora|outeiro|1884-1944",
        surnames=("outeiro",),
        person_ids=(person,),
        year_from=1884,
        year_to=1944,
    )


def test_pasted_rows_become_pending_proposals_and_one_outcome(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    person = a_person(conn)
    item = an_item(conn, person)

    result = paste_results(
        conn,
        item.id,
        TABLE,
        work_dir=tmp_path / "staging",
        media_dir=tmp_path / "media",
    )

    assert result.outcome is ResearchLogOutcome.FOUND
    assert len(result.rows) == 2, "every candidate row is returned, matched or not"
    assert len(result.proposal_ids) == 1, "only the row naming the selected person is queued"
    for proposal_id in result.proposal_ids:
        row = conn.execute(
            "SELECT status FROM proposed_evidence WHERE id = ?", (proposal_id,)
        ).fetchone()
        assert row["status"] == "pending", "a run never accepts a result"

    repository = ResearchRunRepository(conn)
    assert repository.item(item.id).state is ResearchItemState.DONE
    assert repository.latest_outcome(item.search_key) is ResearchLogOutcome.FOUND
    assert repository.is_finished(item.search_key) is True


def test_an_unreadable_page_records_a_failure_and_stays_eligible(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    person = a_person(conn)
    item = an_item(conn, person)

    result = paste_results(
        conn,
        item.id,
        "una nota sin tabla ni encabezado",
        work_dir=tmp_path / "staging",
        media_dir=tmp_path / "media",
        ai_backend="none",
    )

    assert result.outcome is ResearchLogOutcome.FAILED
    assert ResearchRunRepository(conn).is_finished(item.search_key) is False


def test_an_ended_item_refuses_more_results(conn: sqlite3.Connection, tmp_path: Path) -> None:
    person = a_person(conn)
    item = an_item(conn, person)
    repository = ResearchRunRepository(conn)
    repository.set_item_state(item.id, ResearchItemState.DONE, "already pasted")

    with pytest.raises(ResearchRunError, match="already ended"):
        paste_results(
            conn, item.id, TABLE, work_dir=tmp_path / "staging", media_dir=tmp_path / "media"
        )


def test_a_full_page_is_flagged_as_possibly_cut_short(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    assert possibly_short("ar-cemla", 100) is True
    assert possibly_short("ar-cemla", 99) is False
    assert possibly_short("ar-other", 100) is False

    person = a_person(conn)
    item = an_item(conn, person)
    header = "Apellido\tNombre\tEdad\tFecha de Arribo\tBarco\tPuerto\t"
    others = "\n".join("OTERO\tAURORA\t22\t1950/05/28\tCONTE GRANDE\tGENOVA\t" for _ in range(99))
    page = (
        "arribos de inmigrantes a la Argentina\n"
        f"{header}\n{others}\n"
        "FERREIRO\tMANUEL\t19\t1950/05/28\tCONTE GRANDE\tGENOVA\t\n"
    )

    result = paste_results(
        conn, item.id, page, work_dir=tmp_path / "staging", media_dir=tmp_path / "media"
    )

    assert len(result.rows) == 100
    assert result.warning == CUT_SHORT
