# ocr-fallback Specification

## Purpose

Provides local OCR fallback for image intake so scanned documents can yield text when no vision model is available, without using remote services.

## Requirements

### Requirement: Image intake falls back through local OCR engines in order

The system SHALL attempt local OCR for a supported image when vision transcription is unavailable or not selected and the request is not strict. It MUST try available engines in order: PaddleOCR-VL-1.8, OCRia-nano, then Tesseract. The first engine that produces non-empty text MUST be used as the transcript.

#### Scenario: Vision unavailable uses next available OCR engine

- **WHEN** vision transcription cannot run for an image and a later OCR engine is available
- **THEN** the system returns text from the first available engine in the configured order and records that engine name

#### Scenario: Earlier engine missing

- **WHEN** an earlier OCR engine is not installed or not available
- **THEN** the system skips it with a named reason and tries the next engine

### Requirement: OCR fallback is local-only and safe

The system MUST NOT send image content to third-party OCR or AI services during OCR fallback. If no OCR engine is available or no engine produces text, the system MUST return the existing placeholder transcript with no direct tree writes. Strict backend requests MUST keep explicit failure behavior.

#### Scenario: No OCR engine available

- **WHEN** vision transcription cannot run and no configured OCR engine is available
- **THEN** the system returns the placeholder transcript and records that no OCR engine was used

#### Scenario: Strict backend still fails explicitly

- **WHEN** a strict vision backend was requested and vision transcription fails
- **THEN** the system reports the failure explicitly instead of silently falling back to OCR

### Requirement: OCR fallback results are auditable

The system SHALL record the engine that produced an OCR fallback transcript in the intake result. Bulk import item details MUST include the engine or fallback reason when OCR fallback is used.

#### Scenario: Bulk import records OCR engine

- **WHEN** a bulk-imported image uses OCR fallback
- **THEN** the run item detail includes the OCR engine that produced the transcript
