from __future__ import annotations

from pathlib import Path

from genealogy_pro.ai import ocr_fallback


def test_try_ocr_image_uses_first_available_engine_in_order(monkeypatch, tmp_path: Path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        ocr_fallback,
        "_ENGINE_CHECKS",
        {
            "paddleocr_vl_1_8": lambda: (False, "paddleocr package not installed"),
            "ocria_nano": lambda: (True, "available"),
            "tesseract": lambda: (True, "available"),
        },
    )

    def run_ocria(_path: Path) -> str | None:
        calls.append("ocria_nano")
        return "texto OCR"

    def run_tesseract(_path: Path) -> str | None:
        calls.append("tesseract")
        return "should not run"

    monkeypatch.setattr(
        ocr_fallback,
        "_ENGINE_RUNNERS",
        {"paddleocr_vl_1_8": lambda _p: None, "ocria_nano": run_ocria, "tesseract": run_tesseract},
    )

    result = ocr_fallback.try_ocr_image(tmp_path / "scan.jpg")

    assert result.text == "texto OCR"
    assert result.engine == "ocria_nano"
    assert calls == ["ocria_nano"]
    assert "paddleocr_vl_1_8: paddleocr package not installed" in result.reason
    assert "ocria_nano: ok" in result.reason


def test_try_ocr_image_skips_failed_engine_and_tries_next(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        ocr_fallback,
        "_ENGINE_CHECKS",
        {"ocria_nano": lambda: (True, "available"), "tesseract": lambda: (True, "available")},
    )

    def boom(_path: Path) -> str | None:
        raise RuntimeError("boom")

    monkeypatch.setattr(
        ocr_fallback,
        "_ENGINE_RUNNERS",
        {"ocria_nano": boom, "tesseract": lambda _p: "fallback text"},
    )

    result = ocr_fallback.try_ocr_image(tmp_path / "scan.png", engines=("ocria_nano", "tesseract"))

    assert result.text == "fallback text"
    assert result.engine == "tesseract"
    assert "ocria_nano: failed (RuntimeError)" in result.reason


def test_try_ocr_image_returns_none_when_no_engine_produces_text(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        ocr_fallback,
        "_ENGINE_CHECKS",
        {"tesseract": lambda: (False, "tesseract binary not found")},
    )
    monkeypatch.setattr(ocr_fallback, "_ENGINE_RUNNERS", {"tesseract": lambda _p: None})

    result = ocr_fallback.try_ocr_image(tmp_path / "scan.png", engines=("tesseract",))

    assert result.text is None
    assert result.engine is None
    assert "tesseract: tesseract binary not found" in result.reason
