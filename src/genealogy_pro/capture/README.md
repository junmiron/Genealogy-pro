# capture

## Overview
`genealogy_pro.capture` handles local media capture/import and evidence attachment. It copies files into the managed media store and can also create an `Evidence` record (and optional source link) for a captured file.

## Interface
- `CaptureError(RuntimeError)`: capture/import failure. [`media.py:CaptureError`]
- `AddedMedia` (frozen dataclass): result of a media import (`path`, `sha256`, `mime`, `size`, `was_duplicate`). [`media.py:AddedMedia`]
- `CaptureOptions` (frozen dataclass): options for media import (source path, optional preferred name, `sensitive`, `source_id`). [`media.py:CaptureOptions`]
- `guess_mime(name: str) -> str`: guesses MIME type from filename. [`media.py:guess_mime`]
- `add_file(conn, options, *, at) -> AddedMedia`: copies a local file into the media store and returns metadata/dedup info. [`media.py:add_file`]
- `EvidenceOptions` (frozen dataclass): options for evidence creation from a media object (type, note/text fields, sidecar, source link). [`evidence.py:EvidenceOptions`]
- `CapturedEvidence` (frozen dataclass): captured evidence result (`evidence_id`, `media_object_id`, `source_id`). [`evidence.py:CapturedEvidence`]
- `add_evidence(conn, media: AddedMedia, options: EvidenceOptions, *, at) -> CapturedEvidence`: creates evidence/media linkage records for a captured file. [`evidence.py:add_evidence`]

## Invariants
- File import reads the source file from local disk and stores managed media metadata (hash/MIME/size) in the result. [`media.py:add_file`, `media.py:_sha256_of`, `media.py:guess_mime`]
- Evidence capture links evidence to the captured media object and can associate a source when provided. [`evidence.py:add_evidence`, `evidence.py:EvidenceOptions`]
- Capture failures surface as `CaptureError`. [`media.py:CaptureError`]

## Side Effects
- Reads source files from disk and copies content into the managed media store. [`media.py:add_file`, `media.py:_sha256_of`]
- Writes media/evidence records through DB repositories/connection operations. [`evidence.py:add_evidence`]

## Verification
- Run: `pytest`
