"""`/api/conflicts` and the person page's disagreements (Task 1.15; SPEC §6 rule 1, §9).

Same rule as every other router: the HTTP layer reads and decides nothing. It calls the same
`load_conflicts` the CLI calls, so a browser panel cannot disagree with a terminal about what the
database says. The one write here is the sweep, and SPEC §14 acceptance 5 asks for it to be
reachable without a browser -- which is exactly why it is a verb and not a background job.
"""

from __future__ import annotations

import io
import sqlite3
from collections.abc import Iterator
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.cli import main
from genealogy_pro.app.main import create_app
from genealogy_pro.domain.entities import ContradictionResolution
from genealogy_pro.domain.enums import LineageRole, ResolutionOutcome
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import ContradictionRepository
from tests.integration.test_conflicts_view import Corpus


@pytest.fixture
def corpus(tmp_path: Path) -> Iterator[tuple[TestClient, sqlite3.Connection, Path]]:
    """Two mothers for one child and nothing filed yet: the sweep has to do the filing."""
    database = tmp_path / "conflicts.db"
    init_database(database)
    conn = connect(database)
    world = Corpus(conn)
    mother = world.person("Seoane, Rosa", given_name="Rosa", surname="Seoane")
    rival = world.person("Outeiro, Carmen", given_name="Carmen", surname="Outeiro")
    child = world.person("Outeiro, Aurora", given_name="Aurora", surname="Outeiro")
    world.parentage(child, mother, LineageRole.MOTHER)
    world.parentage(child, rival, LineageRole.MOTHER)
    try:
        yield TestClient(create_app(database)), conn, database
    finally:
        conn.close()


def run_cli(argv: list[str]) -> str:
    """Run the real parser and return everything it printed, so the two surfaces can be compared."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        main(argv)
    return buffer.getvalue()


def person_id(conn: sqlite3.Connection, given: str) -> str:
    return conn.execute("SELECT id FROM person WHERE given_name = ?", (given,)).fetchone()["id"]


def test_an_empty_corpus_reports_no_conflicts_before_any_scan(corpus) -> None:
    http, _, _ = corpus
    assert http.get("/api/conflicts").json() == []
    assert http.get("/api/conflicts?person=PER-does-not-exist").json() == []


def test_the_sweep_endpoint_files_what_the_cli_sweep_files(corpus) -> None:
    http, conn, _ = corpus

    report = http.post("/api/conflicts/scan").json()
    assert report["claims_swept"] == 2
    assert report["conflicts_found"] == 1
    assert report["filed"] == 1
    assert report["already_on_file"] == 0
    assert not report["notes"]
    assert len(ContradictionRepository(conn).live_all()) == 1

    second = http.post("/api/conflicts/scan").json()
    assert second["filed"] == 0
    assert second["already_on_file"] == 1
    assert len(ContradictionRepository(conn).live_all()) == 1


def test_a_scanned_person_sees_only_their_own_disagreement(corpus) -> None:
    http, conn, _ = corpus
    child = person_id(conn, "Aurora")

    http.post(f"/api/conflicts/scan?person={child}")
    listed = http.get(f"/api/conflicts?person={child}").json()

    assert len(listed) == 1
    assert listed[0]["subject_label"] == "Aurora Outeiro"
    assert listed[0]["field_name"] == "mother"
    assert listed[0]["severity"] == "major"
    assert listed[0]["resolved"] is False
    assert [side["assertion"] for side in listed[0]["sides"]] == ["Rosa Seoane", "Carmen Outeiro"]
    assert [side["owner"] for side in listed[0]["sides"]] == ["conclusion", "conclusion"]
    assert all(side["sources"] == ["register entry"] for side in listed[0]["sides"])
    assert listed[0]["explanation"]
    assert "%" not in str(listed[0])


def test_the_person_page_carries_the_conflicts_the_panel_needs(corpus) -> None:
    http, conn, _ = corpus
    child = person_id(conn, "Aurora")

    http.post(f"/api/conflicts/scan?person={child}")
    page = http.get(f"/api/person/{child}").json()

    assert len(page["conflicts"]) == 1
    assert page["conflicts"][0]["sides"][0]["claim_id"]
    assert "%" not in str(page["conflicts"])


def test_a_settled_disagreement_is_hidden_until_asked_for(corpus) -> None:
    http, conn, _ = corpus
    http.post("/api/conflicts/scan")
    contradiction = ContradictionRepository(conn).live_all()[0]
    ContradictionRepository(conn).resolve(
        contradiction.id,
        ContradictionResolution(outcome=ResolutionOutcome.RECONCILED),
        reason="both records are right: Rosa is the mother, Carmen raised the child",
    )

    assert http.get("/api/conflicts").json() == []
    shown = http.get("/api/conflicts?include_resolved=true").json()
    assert len(shown) == 1
    assert shown[0]["resolved"] is True
    assert shown[0]["outcome"] == "reconciled"
    assert shown[0]["outcome_label"] == "reconciled: both sides turned out true"
    assert shown[0]["preferred_side"] is None


def test_scanning_one_person_cannot_file_another_persons_disagreement(corpus) -> None:
    http, conn, _ = corpus
    mother = person_id(conn, "Rosa")

    report = http.post(f"/api/conflicts/scan?person={mother}").json()
    assert report["claims_swept"] == 0
    assert report["conflicts_found"] == 0
    assert not ContradictionRepository(conn).live_all()


def test_the_terminal_and_the_api_word_one_conflict_the_same_way(corpus) -> None:
    """One conflict, two surfaces, one wording (ADR-021).

    A researcher who reads `gpro conflicts` and then opens the page must not get two stories about
    the same row. Both call `load_conflicts`, so the check is that neither re-words it on the way
    out.
    """
    http, conn, database = corpus
    http.post("/api/conflicts/scan")
    contradiction = ContradictionRepository(conn).live_all()[0]
    ContradictionRepository(conn).resolve(
        contradiction.id,
        ContradictionResolution(outcome=ResolutionOutcome.RESOLVED_IN_FAVOUR, preferred_side=1),
        reason="the baptism names Rosa; the index card was written from memory",
    )

    api = http.get("/api/conflicts?include_resolved=true").json()[0]
    terminal = run_cli(["conflicts", "--include-resolved", "--db", str(database)])

    assert api["subject_label"] in terminal
    assert f"{api['field_name']}  {api['severity']}" in terminal
    for side in api["sides"]:
        assert f"side {side['side']}: {side['assertion']}" in terminal
    assert api["outcome_label"] in terminal
    assert f"decided in favour of side {api['preferred_side']}" in terminal
    assert "resolved_in_favour" not in terminal
