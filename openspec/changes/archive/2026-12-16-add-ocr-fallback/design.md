# Design

## Context

See `proposal.md` for motivation. `LocalDocumentIntake._transcribe_image()` (`src/genealogy_pro/app/document_intake.py`) tries local vision transcription and falls back to a placeholder string when no usable vision model is available (or when auto-detect fails). Bulk import (`src/genealogy_pro/app/bulk_import.py`) uses `LocalDocumentIntake` and records per-file outcomes; its archived design previously chose explicit errors for unavailable vision backends.

Constraints: local-only processing (no remote OCR/AI), no direct tree writes, optional dependencies must not break default install, strict backend requests keep explicit failure behavior.

## Goals / Non-Goals

**Goals:**
- Provide ordered local OCR fallback for JPG/PNG intake: PaddleOCR-VL-1.8, OCRia-nano, Tesseract.
- Skip unavailable engines with named reasons; use the first engine that returns non-empty text.
- Preserve strict backend failures and existing proposal/review flow.
- Record OCR engine/fallback reason in intake results and bulk import details.

**Non-Goals:**
- PDF OCR, handwriting-specialized models, remote OCR services.
- Auto-downloading models/packages during intake.
- Changing review/claim write invariants.

## Decisions

### 1. OCR adapter boundary in `ai/`
- **Decision:** Add a small OCR adapter module in `src/genealogy_pro/ai/` (e.g. `ocr_fallback.py`) exposing engine availability checks and `ocr_image(path) -> OcrResult(text, engine, reason)`.
- **Rationale:** Keeps model/runtime integration near other AI bridges while leaving intake orchestration in app layer; preserves layering (`app` may import `ai`).
- **Alternative:** Put OCR directly in `document_intake.py` — rejected (harder to test/extend).

### 2. Ordered optional engines
- **Decision:** Try engines in fixed order: `paddleocr_vl_1_8`, `ocria_nano`, `tesseract`. Each adapter returns unavailable when its runtime/package/binary is missing.
- **Rationale:** Matches user-requested priority; graceful degradation.
- **Alternatives:** Configurable order now — deferred; Tesseract-first — rejected by request.

### 3. Engine-specific integration
- **PaddleOCR-VL-1.8:** Use local Python/runtime only when available. Preferred adapter path is PaddleOCR/PaddleX `PaddleOCRVL` pipeline (`pipeline_version="v1.8"`) if installed; do not download models automatically. If runtime/model unavailable, report unavailable and continue.
- **OCRia-nano:** Use `liteparse` Python package with `ocr_backend="ocria-nano"` only when package and local model are present; do not pull models automatically.
- **Tesseract:** Use `pytesseract` + system `tesseract` binary (`shutil.which`). Default language `eng`; allow future config.
- **Rationale:** Local-only and optional; avoids surprise downloads/network.

### 4. Intake behavior
- **Decision:** `_transcribe_image()` tries vision path first (existing). On unavailable/non-strict vision failure, run OCR fallback chain before placeholder. Strict backends (`lmstudio`, `strata`) remain explicit errors.
- **Rationale:** Preserves existing strict semantics while making auto-detect useful.
- **Alternative:** Always OCR before VLM — rejected (lower quality for handwriting/vision-capable setups).

### 5. Audit metadata
- **Decision:** `IngestedDocumentResult`/bulk item details include OCR engine name or fallback reason (`ai_backend`/detail text). No schema migration unless needed.
- **Rationale:** Debuggable runs without widening stored data model.

## Risks / Trade-offs

- [Heavy optional deps] -> optional imports, clear unavailable reasons, no default dependency.
- [Model not present locally] -> treat as unavailable; no auto-download.
- [OCR quality/noise] -> text still enters existing proposal extraction/review queue; confidence not fabricated.
- [PaddleOCR-VL API drift] -> isolate behind adapter; test with mocks.

## Migration Plan

1. Add OCR adapter module + tests.
2. Wire fallback into `LocalDocumentIntake`.
3. Surface metadata in bulk import details.
4. Rollback: remove fallback call path; placeholder behavior remains.

## Open Questions

- PaddleOCR-VL-1.8 local runtime choice for real environments (PaddleOCR pipeline vs vLLM/llama.cpp server adapter). v1 adapter will support the locally installed Python pipeline path; server-backed adapter can follow.
