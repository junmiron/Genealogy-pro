"""`GET /api/claims/{id}/chain`: the chain a browser click answers with (Task 1.14; SPEC §9, §14).

The route reads. It has no decision to make and no verdict of its own: these tests pin that the
JSON a click receives is the same verdict, the same named gaps and the same arithmetic the CLI
prints, and that nothing in the response is a probability. A browser that invented its own
"not proven" would be a second gate, and SPEC §6 rule 5 says the UI never holds a decision.
"""

from __future__ import annotations

import contextlib
import io
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genealogy_pro.app.cli import main
from genealogy_pro.app.exit_codes import EXIT_OK
from genealogy_pro.app.main import create_app
from genealogy_pro.domain.enums import ClaimStatus
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import ClaimRepository
from tests.integration.test_chain_read import TOTAL, build_conclusion


@pytest.fixture
def client(tmp_path: Path) -> Iterator[tuple[TestClient, Path, str]]:
    db_path = tmp_path / "chain.db"
    init_database(db_path)
    conn = connect(db_path)
    claim_id = build_conclusion(conn).claim_id
    conn.close()
    yield TestClient(create_app(db_path)), db_path, claim_id


def chain(http: TestClient, claim_id: str) -> dict:
    return http.get(f"/api/claims/{claim_id}/chain").json()


def cli_chain(claim_id: str, db_path: Path) -> tuple[int, str]:
    """Run `gpro chain` on the same database the client is reading."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        try:
            code = main(["chain", claim_id, "--db", str(db_path)])
        except SystemExit as exc:
            code = 2 if exc.code is None else int(exc.code)
    return code, buffer.getvalue()


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("claim", "claim_support", "evidence", "media_object", "provenance_log")
    }


def test_a_click_returns_every_leg_of_story_5_in_one_response(client) -> None:
    http, _, claim_id = client

    body = chain(http, claim_id)

    assert body["claim_id"] == claim_id
    assert body["claim_type"] == "parent_child"
    assert body["subject_label"] == "Outeiro, Aurora"
    assert body["verdict"] == "proven"
    assert body["proven"] is True
    assert body["failed_conditions"] == []
    assert body["gaps"] == []
    assert body["integrity"] == []
    assert len(body["witnesses"]) == 2
    assert len(body["media"]) == 1
    assert len(body["conflicts"]) == 1
    assert len(body["calculation"]) == 5
    assert len(body["trail"]) >= 2


def test_the_repository_and_the_record_date_travel_with_the_citation(client) -> None:
    http, _, claim_id = client

    witness = chain(http, claim_id)["witnesses"][0]

    assert witness["source_title"] == "Parish register of Santiago"
    assert witness["citation"] == "Parish register of Santiago, folio 12, entry 84"
    assert witness["repository_reference"] == "Archivo Diocesano de Santiago"
    assert witness["record_date"] == "1884"
    assert witness["tier"] == "primary"
    assert witness["provider_name"] == "Diocesan Archive"
    assert witness["root_original_ids"]  # a copy names what it descends from, or itself


def test_a_conflict_arrives_with_both_sides_and_its_settlement_state(client) -> None:
    http, _, claim_id = client

    conflict = chain(http, claim_id)["conflicts"][0]

    assert conflict["field_name"] == "birth_year"
    assert conflict["severity"] == "minor"
    assert conflict["resolved"] is False
    assert conflict["outcome"] is None
    assert sorted(conflict["sides"]) == ["born 1884", "year not stated"]


def test_the_arithmetic_is_points_against_the_budget_never_a_percentage(client) -> None:
    http, _, claim_id = client

    body = chain(http, claim_id)
    components = {item["component"]: item for item in body["calculation"]}

    assert body["score"] == TOTAL
    assert components["source_quality"] == {
        "component": "source_quality",
        "value": 1.0,
        "weight": 30,
    }
    assert components["consistency"]["weight"] == 15
    assert components["consistency"]["value"] == 0.7
    assert "%" not in str(body["verdict"])
    assert "%" not in str(body["calculation"])


def test_the_transcription_leg_shows_what_the_model_read_with_its_own_confidence(client) -> None:
    http, _, claim_id = client

    media = chain(http, claim_id)["media"][0]

    assert media["role"] == "scan of the register page"
    assert media["locator"] == "scans/register-folio-12.png"
    assert media["sha256"]
    assert [segment["confidence"] for segment in media["segments"]] == [97, 41]
    assert media["segments"][0]["text"] == "Aurora, fillo de Jacinto Outeiro"


def test_a_retired_witness_changes_the_verdict_without_changing_the_status(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    reading_before = chain(http, claim_id)
    conn.execute(
        "UPDATE evidence SET tombstoned_at = '2026-10-31T00:00:00' WHERE id IN"
        " (SELECT evidence_id FROM claim_support WHERE claim_id = ?)",
        (claim_id,),
    )
    conn.commit()
    status = conn.execute("SELECT status FROM claim WHERE id = ?", (claim_id,)).fetchone()[0]
    after = chain(http, claim_id)
    conn.close()

    assert reading_before["verdict"] == "proven"
    assert status == ClaimStatus.PROVEN.value  # the row still claims it
    assert after["verdict"] != "proven"
    assert after["proven"] is False
    assert after["witnesses"] == []
    assert "no extract is quoted for this conclusion" in after["gaps"]


def test_a_leg_that_is_absent_is_named_beside_the_verdict_not_folded_into_it(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    conn.execute(
        "UPDATE media_object SET tombstoned_at = '2026-10-31T00:00:00' WHERE id IN"
        " (SELECT id FROM media_object)"
    )
    conn.commit()
    conn.close()

    body = chain(http, claim_id)

    assert body["verdict"] == "proven"
    assert "no scan, photograph or pdf attached to this conclusion" in body["gaps"]
    assert body["media"] == []


def test_a_grafted_audit_entry_is_reported_as_a_broken_link(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    # The log refuses UPDATE, so a break can only arrive as an entry that does not link to its
    # predecessor: exactly what a restore or a grafting tool would produce.
    conn.execute(
        "INSERT INTO provenance_log (id, at, actor_kind, action, entity_id, reason, prev_link)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "evt-grafted",
            "2026-10-31T00:00:00+00:00",
            "user",
            "updated",
            claim_id,
            "grafted",
            "0" * 64,
        ),
    )
    conn.commit()
    conn.close()

    body = chain(http, claim_id)

    assert body["integrity"]
    assert any("does not link to the one before it" in problem for problem in body["integrity"])
    assert body["verdict"] == "proven"  # the gate is a separate question from the trail


def test_an_unknown_conclusion_answers_404_in_the_same_error_shape(client) -> None:
    http, _, _ = client

    response = http.get("/api/claims/CLM-00000000-0000-7000-8000-000000000000/chain")

    assert response.status_code == 404
    assert response.json()["error"] == "RecordNotFoundError"
    assert "no live conclusion" in response.json()["message"]


def test_reading_a_chain_writes_nothing(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    before = counts(conn)
    chain(http, claim_id)
    after = counts(conn)
    conn.close()

    assert before == after


def test_a_withdrawn_conclusion_still_explains_itself(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    ClaimRepository(conn).change_status(
        claim_id, ClaimStatus.REJECTED, reason="decided against on review"
    )
    conn.close()

    body = chain(http, claim_id)

    assert body["status"] == ClaimStatus.REJECTED.value
    assert body["verdict"] == "withdrawn -- decided against, and kept on the record"
    assert body["proven"] is False


def test_a_root_original_is_named_by_title_in_the_json_a_click_gets(client) -> None:
    http, db_path, claim_id = client
    conn = connect(db_path)
    copy_id = conn.execute("SELECT source_id FROM evidence LIMIT 1").fetchone()[0]
    original_id = new_id(IdPrefix.SOURCE)
    conn.execute(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, created_at)"
        " SELECT ?, provider_id, 'Original register page, diocesan archive',"
        " 'folio 1, original page', retrieved_at, tier, ? FROM source WHERE id = ?",
        (original_id, "2026-10-31T00:00:00+00:00", copy_id),
    )
    conn.execute(
        "INSERT INTO source_derivation (derivative_source_id, original_source_id, created_at)"
        " VALUES (?, ?, ?)",
        (copy_id, original_id, "2026-10-31T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    witness = chain(http, claim_id)["witnesses"][0]
    # SPEC §4: an id where a name exists is a lookup the researcher still has to do.
    assert witness["root_original_labels"] == ["Original register page, diocesan archive"]
    assert original_id not in witness["root_original_labels"]


def test_the_cli_and_the_api_say_the_same_words_about_the_same_conclusion(client) -> None:
    """One chain, two readers: SPEC §4 forbids a second verdict invented by the transport."""
    http, db_path, claim_id = client

    body = chain(http, claim_id)
    code, output = cli_chain(claim_id, db_path)
    lines = output.splitlines()

    assert code == EXIT_OK
    assert f"verdict: {body['verdict']}" in output
    assert f"status: {body['status'].lower()}" in output
    for condition in body["failed_conditions"]:
        assert condition in output
    for gap in body["gaps"]:
        assert gap in output
    assert len(lines) > 10  # the CLI prints the same legs, not a summary of them
