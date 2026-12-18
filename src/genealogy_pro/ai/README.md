# ai

## Overview
`genealogy_pro.ai` contains local-AI integration used by Genealogy Pro: backend resolution/preflight, LM Studio/Strata clients, transcription, extraction, narrative drafting, and a read-only DB guard for AI-facing operations.

## Interface
- Backend selection: `Backend`, `resolve_backend`, `backend_from_env`, `preflight_for`; the generic OpenAI-compatible probe is `openai_compatible.preflight`. [`backends.py:*`, `openai_compatible.py:preflight`]
- LM Studio/transport: `AiError` family, `Transport`, `HttpTransport`, `RecordingTransport`, `FixtureTransport`, `ModelCapabilities`, `Preflight`, `TokenBudget`, `ChatClient`, `budget_from_context`, `preflight`. [`lmstudio.py:*`]
- Strata helpers: `base_url_from_env`, `preflight`, `vision_probe`, `probe_embeddings`. [`strata.py:*`]
- Transcription: `ImagePage`, `TranscriptionSettings`, `Segment`, `TranscriptionAnswer`, `transcription_budget`, `transcribe_image`, `transcribe_page`, `review_band`. [`transcription.py:*`]
- Extraction: `CitationPackage`, extraction record/field models, `extract_record`, `validate_field`, `FabricatedCitationError`. [`extraction.py:*`]
- Narrative drafting: `DraftSettings`, `DraftPackage`, `Draft`, `draft_proof_argument`, `render_draft`, `guard_draft`, `drafting_budget`. [`narrative.py:*`]
- Guard: `open_read_only(path)`. [`guard.py:open_read_only`]

## Invariants
- AI access is backend-abstracted and preflighted before use. [`backends.py:resolve_backend`, `lmstudio.py:preflight`, `strata.py:preflight`]
- Extraction validates fields against citation/source text and can reject fabricated citations. [`extraction.py:validate_field`, `extraction.py:FabricatedCitationError`]
- Draft generation is guarded against unsupported/out-of-package claims. [`narrative.py:guard_draft`, `narrative.py:draft_proof_argument`]
- Read-only guard opens DB connections without write intent for AI flows. [`guard.py:open_read_only`]

## Side Effects
- May make local HTTP calls to AI backends (LM Studio/Strata). [`lmstudio.py:HttpTransport`, `strata.py:preflight`]
- Reads image/text inputs for transcription/extraction; no direct source-tree production writes. [`transcription.py:transcribe_page`, `extraction.py:extract_record`]
- `RecordingTransport`/fixtures may read/write fixture data when used by tests/tools. [`lmstudio.py:RecordingTransport`, `lmstudio.py:FixtureTransport`]

## Verification
- Run: `pytest`
