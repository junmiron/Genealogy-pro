# Proposal: backfill import, capture and transcription capability specs

## Why

The research pipeline's three doors are still specified only in SPEC.md: GEDCOM is how the
existing MyHeritage work gets in, capture is how a photographed note becomes evidence, and
transcription-extraction is how a model's reading becomes a suggestion a human decides on.
§4's import identity rules and §5's transcription bands are exactly the rules a change
could quietly break, and they have no other home.

## What Changes

- Add capability spec `gedcom` (lossless 5.5.1 round trip, idempotent re-import, married
  names, inline sources and QUAY, repair report, guarded writes, import budget).
- Add capability spec `capture-manual` (managed media store, content-based dedupe, source
  and citation linkage, failure without partial writes).
- Add capability spec `transcription-extraction` (confidence bands, proposal-only output,
  the review queue as the only door, decision provenance, recorded transcription budget).
- No production code, schema, migration or behavior changes.

## SPEC.md section disposition (batch 3)

| SPEC section | Disposition |
|---|---|
| §4 Import identity and vendor data (idempotent re-import, married names, remote media, QUAY, round-trip fidelity) | Requirements in `gedcom` |
| §5 Transcription review bands | Requirements in `transcription-extraction` |
| §8 GEDCOM, capture and review commands | Surface requirements across the three capabilities |
| §13 30k-record import and VLM transcription targets | Requirements in `gedcom` and `transcription-extraction` |
| §4 Entity list | Already homed in `domain-model` |

## Impact

- Affected specs: `gedcom`, `capture-manual`, `transcription-extraction` (new).
- Affected code: none.
- Retires nothing yet; the final batch deletes `SPEC.md` and `CAPABILITY-MAP.md`.
