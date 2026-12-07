# Design

## Context

See `proposal.md` for motivation. Current code supports one-document local intake for a selected person (`app/document_intake.py`, `app/routes/document_intake.py`) using content-addressed media (`capture/media.py`), local vision transcription (`ai/transcription.py`, `ai/backends.py`), and review proposals (`review/*`, `domain/entities.ProposedEvidence`). The current queue accepts narrow existing-person fact claims and rejects lineage/identity through the queue. There is no batch import, no Mode B person matching, no uncertainty group handling, and PDF is not handled by the image transcription path.

Constraints: local-only processing/storage, no third-party AI/OCR services, no direct tree writes, no new person creation, no relationship proposals in v1.

## Goals / Non-Goals

**Goals:**
- Bulk import JPG/PNG folders (recursive) from web panel.
- Reuse local vision transcription and workspace media storage.
- Produce review proposals for birth/death/marriage dates+years when evidenced.
- Support Mode A (selected person) and Mode B (match existing people only) with strict rules.
- Persist batch manifest in DB (source of truth) and provide exportable run report.
- Make reruns idempotent.

**Non-Goals:**
- PDF import, CLI, OCRia/Tesseract fallback.
- New person creation, relationship proposals, identity/lineage queue changes.
- Auto-research/web scraping/Playwright.
- Auto-commit/auto-merge.

## Decisions

### 1. Web panel only, batch service behind API
- **Decision:** Add a bulk-import service used by web API/routes; no CLI in v1.
- **Rationale:** User chose web panel only; service layer keeps future CLI possible.
- **Alternative:** CLI only / both now — rejected (more surface, not requested).

### 2. JPG/PNG only, recursive scan
- **Decision:** Accept `.jpg/.jpeg/.png` recursively. Skip unsupported files with report entries.
- **Rationale:** Matches current image transcription path; PDF needs renderer/page pipeline.
- **Alternative:** Include PDF now — rejected (not implemented; adds dependency/cost).

### 3. Workspace-correct storage + content-addressed media
- **Decision:** Route through active workspace DB/media dir; reuse `capture.media.add_file()` SHA-256 dedupe.
- **Rationale:** Avoid hardcoded `data/media`; prevent duplicate media bytes.
- **Alternative:** New import store — rejected (duplicates existing media store).

### 4. Local vision transcription only
- **Decision:** Reuse existing local vision backend/transcription path; record model/prompt/confidence/segments.
- **Rationale:** Local-only constraint and existing working path.
- **Alternative:** Add OCRia/Tesseract fallback — deferred.

### 5. Evidence-first extraction
- **Decision:** Extract birth/death/marriage dates+years when evidenced; keep raw OCR text/segments/quotes; no hardcoded confidence.
- **Rationale:** Fits review invariants and auditability; avoids fake precision.
- **Alternative:** Regex years only — rejected (too weak; user chose dates+years when evidenced).

### 6. Mode B matching (strict, pure function)
- **Decision:** Confident = normalized full name + birth year (±1). Ambiguous = top 2 match normalized full name and one corroborator (place or date) with no decisive difference. No match = unmatched. No year-only attach, no new person.
- **Normalization:** Unicode normalization, case-fold, trim/collapse spaces, remove diacritics, ignore punctuation (hyphens -> spaces; apostrophes/periods removed). No surname/given swap, no maiden/married variants in v1.
- **Rationale:** User-defined rule; reduces false positives.
- **Alternative:** Fuzzy/ML matching — rejected (opaque, risky).

### 7. Option A proposal model extension
- **Decision:** Additive migration extends `proposed_evidence` for batch run reference, match group id, match status, match reason, and needed nullable metadata. Existing rows remain valid.
- **Rationale:** Keeps review in one queue; minimal extension.
- **Alternative:** Separate review table/workflow — rejected (duplicate workflow).

### 8. Unmatched handling
- **Decision:** Unmatched/unclear items go to batch report/manifest only (no review-queue row). v1 action: view details.
- **Rationale:** User decision; avoids queue noise and nullable-subject proposal complexity.
- **Alternative:** Queue unmatched rows — rejected for v1.

### 9. Uncertain sibling resolution
- **Decision:** Ambiguous cases create two uncertain proposals linked by `match_group_id`. Accepting one auto-rejects pending siblings in same group with audit note.
- **Rationale:** Prevents duplicate/conflicting acceptance.
- **Alternative:** Leave siblings pending — rejected (user chose auto-reject).

### 10. Manifest/idempotency
- **Decision:** DB is source of truth for batch runs/files/results; provide exportable run report. Duplicate key: `file hash + mode + target person`.
- **Rationale:** Durable/resumable/queryable; simple v1 dedupe rule.
- **Alternative:** File hash only — rejected (blocks valid Mode A reuse for different person). Hash+fact — deferred complexity.

## Risks / Trade-offs

- [Wrong-person match] -> strict full-name + birth-year (±1) rule, corroborator ambiguity, no year-only attach, review approval required.
- [Duplicate proposals on rerun] -> DB manifest + duplicate key + media SHA-256 reuse.
- [Long-running batch blocks UI] -> serial per-file processing, persisted progress, web status polling/report.
- [Vision backend unavailable] -> explicit per-file/run error, no silent fallback to remote services.
- [Schema change affects review code] -> additive nullable fields, backward-compatible reads, targeted tests.
- [Extraction quality varies by scan/language/handwriting] -> evidence-first proposals, keep OCR text/segments, confidence from model/segments.

## Migration Plan

1. Add additive migration for `proposed_evidence` metadata and indexes.
2. Add batch manifest/report tables or records in workspace DB (design detail in tasks).
3. Deploy code paths behind web panel; existing intake/review flows remain unchanged.
4. Rollback: disable bulk import entry point; leave additive schema/data intact (no destructive rollback).

## Open Questions

- None blocking proposal/design. Name-normalization v2 (surname/given swap, maiden/married variants) remains deferred as review suggestions, not automatic matches.
