"""`GET /api/persons/<id>/report` and `GET /api/claims/<id>/argument` (Task 2.2, SPEC §9, §14).

The route returns a page, not a payload, and that is the claim being tested: the browser's Print
command must produce the same document the CLI writes. If the API returned JSON and the front end
assembled the report, the printed page and the terminal report would be two renderers of one
conclusion — the exact thing ADR-019 forbids.

So the tests compare the API's bytes with the CLI's, check the living rule reaches the page through
the same query the export uses, and confirm a retired conclusion answers 404 rather than printing a
report from rows nothing live may read (SPEC §6 rule 4).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app
from genealogy_pro.app.report_view import build_person_report, build_proof_report
from genealogy_pro.domain.enums import TriState
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from tests.integration.test_chain_read import build_conclusion


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, sqlite3.Connection, str]]:
    """One proven conclusion over an HTTP client, with the same database open beside it."""
    database = tmp_path / "report_api.db"
    init_database(database)
    conn = connect(database)
    conclusion = build_conclusion(conn)
    yield TestClient(create_app(database, web_dir=None)), conn, conclusion.claim_id
    conn.close()


def test_the_person_route_answers_with_a_printable_page(api) -> None:
    client, conn, claim_id = api
    person_id = conn.execute(
        "SELECT subject_person_id FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()["subject_person_id"]

    response = client.get(f"/api/persons/{person_id}/report")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert page.startswith("<!DOCTYPE html>")
    assert "<h1>Research report:" in page
    assert "Chronology" in page


def test_the_api_page_and_the_cli_page_are_the_same_bytes(api) -> None:
    client, conn, claim_id = api
    person_id = conn.execute(
        "SELECT subject_person_id FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()["subject_person_id"]

    via_http = client.get(f"/api/persons/{person_id}/report?year=2026").text
    built = build_person_report(conn, person_id, reference_year=2026).to_html()

    assert via_http == built, (
        "two renderers of one report would print two answers; the route reuses the builder"
    )
    assert "measured against 2026" in via_http


def test_the_argument_route_prints_the_chain_and_its_missing_legs(api) -> None:
    client, _, claim_id = api

    page = client.get(f"/api/claims/{claim_id}/argument").text

    assert "<h2>What the documents say</h2>" in page
    assert "<h2>What is missing</h2>" in page
    assert "fillo de Jacinto Outeiro" in page, "a living-free subject's quotation is printed"
    assert "Trail" in page, "SPEC §12: the audit trail travels with the conclusion"


def test_a_living_subject_gets_the_same_redaction_on_the_page_as_in_an_export(api) -> None:
    client, conn, claim_id = api
    person_id = conn.execute(
        "SELECT subject_person_id FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()["subject_person_id"]
    conn.execute("UPDATE person SET living = ? WHERE id = ?", (str(TriState.YES), person_id))
    conn.commit()

    page = client.get(f"/api/claims/{claim_id}/argument").text

    assert "Quotation withheld" in page
    assert "fillo de Jacinto Outeiro" not in page
    assert "Parish register of Santiago" in page, "the document is still named so it can be found"


def test_the_argument_route_reuses_the_same_builder_the_cli_writes(api) -> None:
    client, conn, claim_id = api

    assert (
        client.get(f"/api/claims/{claim_id}/argument").text
        == build_proof_report(conn, claim_id).to_html()
    )


def test_a_retired_conclusion_answers_404(api) -> None:
    client, conn, claim_id = api
    conn.execute(
        "UPDATE claim SET tombstoned_at = ? WHERE id = ?",
        ("2026-11-10T09:00:00+00:00", claim_id),
    )
    conn.commit()

    response = client.get(f"/api/claims/{claim_id}/argument")

    assert response.status_code == 404
    assert "no live conclusion" in response.json()["message"]


def test_an_unknown_person_answers_404_not_a_blank_page(api) -> None:
    client, _, _ = api

    response = client.get("/api/persons/PER-00000000-0000-7000-8000-000000000000/report")

    assert response.status_code == 404
    assert "no live person" in response.json()["message"]


def test_the_report_names_its_own_reference_year_and_no_other_date(api) -> None:
    """A printed report must say what year its living rule assumed, and never print a clock."""
    client, conn, claim_id = api
    person_id = conn.execute(
        "SELECT subject_person_id FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()["subject_person_id"]

    without_year = client.get(f"/api/persons/{person_id}/report").text
    with_year = client.get(f"/api/persons/{person_id}/report?year=1999").text

    assert "living status as the record stores it" in without_year
    assert "measured against 1999" in with_year
    assert without_year != with_year, "the year is a question the caller asks, not a clock reading"


def test_no_report_page_anywhere_prints_a_percentage(api) -> None:
    client, conn, claim_id = api
    person_id = conn.execute(
        "SELECT subject_person_id FROM claim WHERE id = ?", (claim_id,)
    ).fetchone()["subject_person_id"]

    for page in (
        client.get(f"/api/persons/{person_id}/report").text,
        client.get(f"/api/claims/{claim_id}/argument").text,
    ):
        body = page.split("</style>", 1)[1]
        assert "%" not in body, "SPEC §4: confidence is a band and a total, never a percent"
