# Proposal

## Why

Document intake currently falls back to a placeholder message when no local vision model is available, so scanned JPG/PNG images produce no usable text or facts unless a vision model is running. A local OCR fallback chain lets intake extract text on machines without a vision model while keeping processing local and review-gated.

## What Changes

- Add a local OCR fallback chain for image intake when vision transcription is unavailable or not selected: PaddleOCR-VL-1.8 (0.9B) first, OCRia-nano second, Tesseract (pytesseract + system binary) third.
- Make each OCR engine optional: detect availability, skip unavailable engines with a named reason, and try the next engine in order.
- Keep the current placeholder only when no OCR engine is available or all engines fail to produce text; strict backend requests (`lmstudio`, `strata`) keep explicit failure behavior.
- Record which engine produced the transcript (or that fallback was used) in intake results/manifests.
- Keep all OCR local-only; no remote OCR/AI service calls, no direct tree writes, no new person creation.

## Capabilities

### New Capabilities
- `ocr-fallback`: Local, ordered OCR fallback for image document intake when vision transcription is unavailable, producing reviewable extracted text without third-party services.

### Modified Capabilities
- None.

## Impact

- Code: `src/genealogy_pro/app/document_intake.py` (fallback chain), `src/genealogy_pro/app/bulk_import.py` (surface engine/result metadata as needed), new OCR adapter/module under `src/genealogy_pro/ai/` or `src/genealogy_pro/app/` (implementation choice in design).
- Dependencies: optional OCR runtimes/packages (PaddleOCR-VL-1.8 stack, `liteparse` for OCRia-nano model runtime, `pytesseract` + system Tesseract). Missing deps must not break default install.
- Tests: unit tests for engine selection/order/availability and intake fallback behavior; integration/bulk-import coverage for manifest/result metadata.
- Specs: new delta spec for `ocr-fallback`; no existing spec requirement changes expected.
