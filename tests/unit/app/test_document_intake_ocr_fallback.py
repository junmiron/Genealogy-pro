from __future__ import annotations

from pathlib import Path

import pytest

from genealogy_pro.ai.ocr_fallback import OcrResult
from genealogy_pro.app.document_intake import LocalDocumentIntake
from genealogy_pro.app.tree_authoring import create_person_canvas
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def _setup(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)
    person = create_person_canvas(conn, given_name="Ana", surname="Perez", sex="F")
    img = tmp_path / "scan.png"
    img.write_bytes(b"fakepng")
    intake = LocalDocumentIntake(conn, media_dir=tmp_path / "media")
    return conn, person, img, intake


def test_image_intake_uses_ocr_fallback_when_vision_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    _conn, person, img, intake = _setup(tmp_path)

    def fake_ocr(_path: Path, **_kwargs):
        return OcrResult(
            text="Nacimiento 1945 Ana Perez", engine="tesseract", reason="tesseract: ok"
        )

    monkeypatch.setattr("genealogy_pro.app.document_intake.try_ocr_image", fake_ocr)

    res = intake.ingest_document(
        img,
        document_type="birth_certificate",
        subject_person_id=person.id,
        ai_backend=None,
    )

    assert res.transcription == "Nacimiento 1945 Ana Perez"
    assert res.ai_backend == "ocr:tesseract"
    assert res.model_id == "tesseract"
    assert res.proposals_created >= 1


def test_strict_backend_does_not_use_ocr_fallback(tmp_path: Path, monkeypatch) -> None:
    _conn, person, img, intake = _setup(tmp_path)

    def fake_ocr(_path: Path, **_kwargs):
        raise AssertionError("OCR fallback must not run for strict backends")

    monkeypatch.setattr("genealogy_pro.app.document_intake.try_ocr_image", fake_ocr)

    with pytest.raises(RuntimeError):
        intake.ingest_document(
            img,
            document_type="birth_certificate",
            subject_person_id=person.id,
            ai_backend="lmstudio",
            ai_base_url="http://127.0.0.1:9",
        )


def test_backend_none_uses_ocr_fallback(tmp_path: Path, monkeypatch) -> None:
    _conn, person, img, intake = _setup(tmp_path)

    monkeypatch.setattr(
        "genealogy_pro.app.document_intake.try_ocr_image",
        lambda _path, **_kw: OcrResult(text="Defuncion 1980", engine="ocria_nano", reason="ok"),
    )

    res = intake.ingest_document(
        img,
        document_type="death_certificate",
        subject_person_id=person.id,
        ai_backend="none",
    )

    assert res.ai_backend == "ocr:ocria_nano"
    assert "1980" in res.transcription
