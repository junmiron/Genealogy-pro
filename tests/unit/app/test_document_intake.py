"""Unit tests for LocalDocumentIntake."""

from pathlib import Path

from genealogy_pro.app.document_intake import LocalDocumentIntake
from genealogy_pro.app.tree_authoring import create_person_canvas
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def test_document_intake_workflow(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)
    media_dir = tmp_path / "media"

    # Create subject person
    person = create_person_canvas(
        conn,
        given_name="Arnoldo",
        surname="Miron",
        sex="M",
    )

    # Create dummy local document file
    doc_file = tmp_path / "partida_nacimiento_arnoldo.txt"
    doc_file.write_text(
        "Certifico que en el año 1945 nació en La Tambora, Chaco, Arnoldo Miron.\n"
        "Padre: Jose Antonio Miron. Madre: Catalina Puppo.\n",
        encoding="utf-8",
    )

    intake = LocalDocumentIntake(conn, media_dir=media_dir)
    res = intake.ingest_document(
        doc_file,
        document_type="birth_certificate",
        subject_person_id=person.id,
        title="Partida de Nacimiento de Arnoldo Miron",
    )

    assert res.media_id.startswith("MED-")
    assert res.source_id.startswith("SRC-")
    assert res.segments_count >= 2
    assert res.proposals_created >= 1

    # Verify proposal is recorded in proposed_evidence table
    row = conn.execute(
        "SELECT claim_type, value, status FROM proposed_evidence WHERE id = ?",
        (res.proposal_ids[0],),
    ).fetchone()
    assert row is not None
    assert row["claim_type"] == "birth"
    assert row["value"] == "1945"
    assert row["status"] == "pending"
