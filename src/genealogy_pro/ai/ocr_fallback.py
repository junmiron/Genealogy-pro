"""Local OCR fallback chain for image intake.

Optional engines only: unavailable runtimes are skipped with a named reason.
No remote OCR/AI calls and no model downloads.
"""

from __future__ import annotations

import importlib
import importlib.util
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

OCR_ENGINE_ORDER: tuple[str, ...] = ("paddleocr_vl_1_8", "ocria_nano", "tesseract")


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str | None
    engine: str | None
    reason: str
    attempts: tuple[str, ...] = ()


def _normalize_text(text: object) -> str | None:
    if not isinstance(text, str):
        return None
    cleaned = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    return cleaned or None


def _available_paddleocr_vl() -> tuple[bool, str]:
    if importlib.util.find_spec("paddleocr") is None:
        return False, "paddleocr package not installed"
    return True, "available"


def _run_paddleocr_vl(path: Path) -> str | None:
    paddleocr = importlib.import_module("paddleocr")
    pipeline = paddleocr.PaddleOCRVL(pipeline_version="v1.8")
    output = pipeline.predict(str(path))
    chunks: list[str] = []
    for res in output:
        text = getattr(res, "text", None)
        if isinstance(text, str) and text.strip():
            chunks.append(text.strip())
            continue
        if isinstance(res, dict):
            for key in ("text", "rec_text", "content"):
                value = res.get(key)
                if isinstance(value, str) and value.strip():
                    chunks.append(value.strip())
                    break
            continue
        to_dict = getattr(res, "to_dict", None)
        if callable(to_dict):
            data = to_dict()
            if isinstance(data, dict):
                for key in ("text", "rec_text", "content"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        chunks.append(value.strip())
                        break
    return _normalize_text("\n".join(chunks))


def _available_ocria_nano() -> tuple[bool, str]:
    if importlib.util.find_spec("liteparse") is None:
        return False, "liteparse package not installed"
    return True, "available"


def _run_ocria_nano(path: Path) -> str | None:
    liteparse = importlib.import_module("liteparse")
    parser = liteparse.LiteParse(ocr_backend="ocria-nano")
    result = parser.parse(str(path))
    text = getattr(result, "text", None)
    return _normalize_text(text)


def _available_tesseract() -> tuple[bool, str]:
    if importlib.util.find_spec("pytesseract") is None:
        return False, "pytesseract package not installed"
    if shutil.which("tesseract") is None:
        return False, "tesseract binary not found"
    return True, "available"


def _run_tesseract(path: Path) -> str | None:
    pytesseract = importlib.import_module("pytesseract")
    pil_image = importlib.import_module("PIL.Image")
    with pil_image.open(path) as image:
        text = pytesseract.image_to_string(image)
    return _normalize_text(text)


_ENGINE_CHECKS: dict[str, Callable[[], tuple[bool, str]]] = {
    "paddleocr_vl_1_8": _available_paddleocr_vl,
    "ocria_nano": _available_ocria_nano,
    "tesseract": _available_tesseract,
}
_ENGINE_RUNNERS: dict[str, Callable[[Path], str | None]] = {
    "paddleocr_vl_1_8": _run_paddleocr_vl,
    "ocria_nano": _run_ocria_nano,
    "tesseract": _run_tesseract,
}


def try_ocr_image(path: Path, *, engines: tuple[str, ...] = OCR_ENGINE_ORDER) -> OcrResult:
    """Try local OCR engines in order and return first non-empty text."""
    attempts: list[str] = []
    for engine in engines:
        check = _ENGINE_CHECKS.get(engine)
        run = _ENGINE_RUNNERS.get(engine)
        if check is None or run is None:
            attempts.append(f"{engine}: unknown engine")
            continue
        ok, reason = check()
        if not ok:
            attempts.append(f"{engine}: {reason}")
            continue
        try:
            text = run(path)
        except Exception as exc:  # optional runtime failures must not crash intake
            attempts.append(f"{engine}: failed ({exc.__class__.__name__})")
            continue
        if text:
            attempts.append(f"{engine}: ok")
            return OcrResult(
                text=text, engine=engine, reason="; ".join(attempts), attempts=tuple(attempts)
            )
        attempts.append(f"{engine}: no text")
    reason = "; ".join(attempts) if attempts else "no OCR engines configured"
    return OcrResult(text=None, engine=None, reason=reason, attempts=tuple(attempts))
