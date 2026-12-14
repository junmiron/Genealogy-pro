"""Arrival records over the HTTP surface: pasted text, an unreadable file, no person, no match.

The route is the browser's only door, so the rules the parser enforces are re-checked here as
the response a screen actually receives: rows read, reasons for the rows not queued, and the
page's own count warning.
"""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app

CEMLA = Path("tests/fixtures/arrivals/cemla.txt")


def _client(tmp_path: Path) -> tuple[TestClient, str]:
    app = create_app(tmp_path / "test.db")
    client = TestClient(app)
    person = client.post(
        "/api/tree/authoring/persons",
        json={"given_name": "Manuel", "surname": "Ferreiro", "sex": "M", "living": "no"},
    )
    assert person.status_code == 201
    return client, person.json()["id"]


def test_pasted_text_with_no_file_is_accepted(tmp_path: Path) -> None:
    client, person_id = _client(tmp_path)

    res = client.post(
        "/api/intake/document",
        json={
            "raw_text": CEMLA.read_text(encoding="utf-8"),
            "document_type": "immigration_record",
            "subject_person_id": person_id,
            "ai_backend": "none",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["proposals_created"] == 1
    assert len(data["arrival_rows"]) == 1
    queue = client.get(f"/api/review/queue?person={person_id}").json()
    assert [entry["proposal"]["claim_type"] for entry in queue] == ["migration"]


def test_a_pdf_as_an_arrival_record_reports_it_cannot_be_read(tmp_path: Path) -> None:
    client, person_id = _client(tmp_path)
    pdf = base64.b64encode(b"%PDF-1.4 not really a pdf").decode("ascii")

    res = client.post(
        "/api/intake/document",
        json={
            "file_content_base64": pdf,
            "file_name": "scan.pdf",
            "document_type": "immigration_record",
            "subject_person_id": person_id,
            "ai_backend": "none",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["proposals_created"] == 0
    assert any("cannot be read" in reason for reason in data["arrival_reasons"])


def test_no_person_reports_the_rows_and_queues_nothing(tmp_path: Path) -> None:
    client, _person_id = _client(tmp_path)

    res = client.post(
        "/api/intake/document",
        json={
            "raw_text": CEMLA.read_text(encoding="utf-8"),
            "document_type": "immigration_record",
            "ai_backend": "none",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["proposals_created"] == 0
    assert len(data["arrival_rows"]) == 1
    assert any("no person selected" in reason for reason in data["arrival_reasons"])
    assert client.get("/api/review/queue").json() == []


def test_no_row_matches_lists_the_rows_and_the_reason(tmp_path: Path) -> None:
    client, person_id = _client(tmp_path)
    table = (
        "Apellido\tNombre\tEdad\tBarco\tFecha de Arribo\tDestino\n"
        "GOMEZ\tJUAN\t30\tCONTE GRANDE\t1950/05/28\tBuenos Aires\n"
        "LOPEZ\tANA\t25\tCONTE GRANDE\t1950/05/28\tBuenos Aires\n"
    )

    res = client.post(
        "/api/intake/document",
        json={
            "raw_text": table,
            "document_type": "immigration_record",
            "subject_person_id": person_id,
            "ai_backend": "none",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["proposals_created"] == 0
    assert len(data["arrival_rows"]) == 2
    assert len(data["arrival_reasons"]) == 2
    assert client.get(f"/api/review/queue?person={person_id}").json() == []


def test_a_partial_result_count_is_reported_to_the_screen(tmp_path: Path) -> None:
    client, person_id = _client(tmp_path)
    text = CEMLA.read_text(encoding="utf-8").replace(
        "Se obtuvieron 1 resultados", "Se obtuvieron 12 resultados"
    )

    res = client.post(
        "/api/intake/document",
        json={
            "raw_text": text,
            "document_type": "immigration_record",
            "subject_person_id": person_id,
            "ai_backend": "none",
        },
    )

    assert res.status_code == 200
    warning = res.json()["arrival_warning"]
    assert warning is not None
    assert "1" in warning and "12" in warning
