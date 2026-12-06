"""Integration tests for Document Intake API with file explorer and local path modes."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app


def test_document_intake_api_modes(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    app = create_app(db_path)
    client = TestClient(app)

    # Create a person
    res_person = client.post(
        "/api/tree/authoring/persons",
        json={"given_name": "Juan", "surname": "Polonia", "sex": "M", "living": "no"},
    )
    assert res_person.status_code == 201
    person_id = res_person.json()["id"]

    # 1. Test File Explorer / Upload mode using base64 (with image file and paleographic notes)
    sample_content = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00"
    b64_str = f"data:image/jpeg;base64,{base64.b64encode(sample_content).decode('ascii')}"

    res_upload = client.post(
        "/api/intake/document",
        json={
            "file_content_base64": b64_str,
            "file_name": "IMG_2972.JPG",
            "document_type": "birth_certificate",
            "subject_person_id": person_id,
            "title": "Partida de Nacimiento IMG_2972",
            "raw_text": "Certifico nacimiento en el anio 1920 en Varsovia.",
        },
    )
    assert res_upload.status_code == 200
    upload_data = res_upload.json()
    assert upload_data["media_id"].startswith("MED-")
    assert upload_data["source_id"].startswith("SRC-")
    assert upload_data["proposals_created"] >= 1

    # Check Review Queue received the proposal
    res_queue = client.get(f"/api/review/queue?person={person_id}")
    assert res_queue.status_code == 200
    queue = res_queue.json()
    assert len(queue) >= 1
    assert any(q["proposal"]["value"] == "1920" for q in queue)

    # 2. Test Local Path with surrounding quotes (as Windows File Explorer "Copy as Path" produces)
    disk_file = tmp_path / "doc_with_quotes.txt"
    disk_file.write_text(
        "Certificado de Defuncion expedido en 1980 en Buenos Aires.\nFallecido: Juan Polonia.\n",
        encoding="utf-8",
    )
    quoted_path = f'"{disk_file}"'

    res_quoted = client.post(
        "/api/intake/document",
        json={
            "file_path": quoted_path,
            "document_type": "death_certificate",
            "subject_person_id": person_id,
        },
    )
    assert res_quoted.status_code == 200
    quoted_data = res_quoted.json()
    assert quoted_data["media_id"].startswith("MED-")

    # 3. Test Non-existent file path -> 404 with helpful message
    res_missing = client.post(
        "/api/intake/document",
        json={
            "file_path": "C:\\non_existent_folder\\fake_image.jpg",
            "document_type": "birth_certificate",
        },
    )
    assert res_missing.status_code == 404
    assert "No se encontró el archivo" in res_missing.json()["detail"]
    assert "explorador de archivos" in res_missing.json()["detail"]

    # 4. Test missing both file_path and file_content_base64 -> 400
    res_empty = client.post(
        "/api/intake/document",
        json={"document_type": "birth_certificate"},
    )
    assert res_empty.status_code == 400
    assert "explorador" in res_empty.json()["detail"]

    # 5. Test passing explicit model_id and handling offline LM Studio server
    res_model_offline = client.post(
        "/api/intake/document",
        json={
            "file_content_base64": b64_str,
            "file_name": "cert.jpg",
            "document_type": "birth_certificate",
            "ai_backend": "lmstudio",
            "ai_base_url": "http://127.0.0.1:19999",
            "model_id": "qwen2.5-vl-7b-instruct",
        },
    )
    assert res_model_offline.status_code == 400
    assert "lmstudio no disponible" in res_model_offline.json()["detail"].lower()

    # 6. Plain base64 without a data-URI prefix is decoded as-is
    plain_b64 = base64.b64encode(b"Certificado sin prefijo de datos.\n").decode("ascii")
    res_plain = client.post(
        "/api/intake/document",
        json={
            "file_content_base64": plain_b64,
            "file_name": "nota.txt",
            "document_type": "death_certificate",
            "subject_person_id": person_id,
            "raw_text": "Certificado sin prefijo de datos.",
        },
    )
    assert res_plain.status_code == 200
    assert res_plain.json()["media_id"].startswith("MED-")

    # 7. A data URI with an empty payload is refused as empty
    res_blank = client.post(
        "/api/intake/document",
        json={"file_content_base64": "data:text/plain;base64,"},
    )
    assert res_blank.status_code == 400
    assert "vacío" in res_blank.json()["detail"]
