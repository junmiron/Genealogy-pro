"""Arrival records through the upload corridor: rows read, rows queued, reasons kept."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from genealogy_pro.ai.arrivals import ModelArrivalRow
from genealogy_pro.ai.lmstudio import ModelCapabilities, Preflight
from genealogy_pro.app import document_intake
from genealogy_pro.app.document_intake import LocalDocumentIntake
from genealogy_pro.app.tree_authoring import create_person_canvas
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

CEMLA = Path("tests/fixtures/arrivals/cemla.txt")


def _setup(tmp_path: Path) -> tuple[sqlite3.Connection, str, LocalDocumentIntake]:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)
    person = create_person_canvas(conn, given_name="Manuel", surname="Ferreiro", sex="M")
    return conn, person.id, LocalDocumentIntake(conn, media_dir=tmp_path / "media")


def _proposals(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT claim_type, value, event_date, model_id, match_status, extracted_text "
            "FROM proposed_evidence ORDER BY created_at"
        )
    )


def test_a_results_table_is_read_with_no_model(tmp_path: Path) -> None:
    conn, person_id, intake = _setup(tmp_path)
    document = tmp_path / "cemla.txt"
    document.write_bytes(CEMLA.read_bytes())

    res = intake.ingest_document(
        document,
        document_type="immigration_record",
        subject_person_id=person_id,
        ai_backend="none",
    )

    assert res.proposals_created == 1
    assert len(res.arrival_rows) == 1
    row = _proposals(conn)[0]
    assert row["claim_type"] == "migration"
    assert row["value"] == "Argentina"
    assert row["event_date"] == "1950-05-28"
    assert row["model_id"] == "arrivals-delimited-v1"
    assert "1950/05/28" in row["extracted_text"]
    conn.close()


def test_an_arrival_source_type_is_one_migration_analysis_reads(tmp_path: Path) -> None:
    conn, person_id, intake = _setup(tmp_path)
    document = tmp_path / "cemla.txt"
    document.write_bytes(CEMLA.read_bytes())

    intake.ingest_document(
        document,
        document_type="immigration_record",
        subject_person_id=person_id,
        ai_backend="none",
    )

    source_type = conn.execute("SELECT source_type FROM source").fetchone()["source_type"]
    assert source_type == "immigration"
    conn.close()


def test_free_text_is_read_by_a_stub_model(tmp_path: Path, monkeypatch) -> None:
    conn, person_id, intake = _setup(tmp_path)
    document = tmp_path / "page.txt"
    document.write_text(
        "Born 1884 in Pontevedra. Arrived Buenos Aires 1903 aboard the Cap Roca.",
        encoding="utf-8",
    )
    quote = "Arrived Buenos Aires 1903 aboard the Cap Roca."

    monkeypatch.setattr(
        document_intake,
        "resolve_backend",
        lambda _name: type(
            "Stub",
            (),
            {
                "name": "stub",
                "base_url": lambda self: "http://stub",
                "probe": lambda self, _url, timeout=10.0: Preflight(
                    available=True,
                    base_url="http://stub",
                    models=(
                        ModelCapabilities(
                            model_id="stub-model",
                            context_length=8192,
                            vision=False,
                            embeddings=False,
                            loaded=True,
                        ),
                    ),
                ),
            },
        )(),
    )
    monkeypatch.setattr(
        document_intake,
        "extract_arrivals",
        lambda *_a, **_k: (
            ModelArrivalRow(
                name="Manuel Ferreiro",
                quote=quote,
                arrival_date="1903",
                ship="Cap Roca",
                destination="Buenos Aires",
            ),
        ),
    )

    res = intake.ingest_document(
        document,
        document_type="immigration_record",
        subject_person_id=person_id,
        ai_backend="lmstudio",
    )

    assert res.proposals_created == 1
    row = _proposals(conn)[0]
    assert row["claim_type"] == "migration"
    assert row["event_date"] == "1903"
    assert row["model_id"] == "stub-model"
    conn.close()


def test_a_pdf_as_an_arrival_record_says_it_cannot_be_read(tmp_path: Path) -> None:
    conn, person_id, intake = _setup(tmp_path)
    document = tmp_path / "scan.pdf"
    document.write_bytes(b"%PDF-1.4 not really")

    res = intake.ingest_document(
        document,
        document_type="immigration_record",
        subject_person_id=person_id,
        ai_backend="none",
    )

    assert res.proposals_created == 0
    assert any("cannot be read" in reason for reason in res.arrival_reasons)
    conn.close()


def test_no_person_reports_rows_and_queues_nothing(tmp_path: Path) -> None:
    conn, _person_id, intake = _setup(tmp_path)
    document = tmp_path / "cemla.txt"
    document.write_bytes(CEMLA.read_bytes())

    res = intake.ingest_document(
        document,
        document_type="immigration_record",
        subject_person_id=None,
        ai_backend="none",
    )

    assert res.proposals_created == 0
    assert len(res.arrival_rows) == 1
    assert any("no person selected" in reason for reason in res.arrival_reasons)
    assert _proposals(conn) == []
    conn.close()
