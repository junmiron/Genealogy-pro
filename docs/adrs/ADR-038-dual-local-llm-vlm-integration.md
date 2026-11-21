# ADR-038: Dual Local LLM/VLM Integration (LM Studio & Strata) with Offline Fallback

## Context

The Genealogical Proof Standard (GPS) and local document intake require analyzing unstructured historical records (handwritten letters, parish certificates, photos) and formulating archival search strategies. Cloud AI services (OpenAI, Anthropic) compromise privacy by sending private family records to third-party servers.

Users specifically requested first-class support for both **LM Studio** and **Strata** as local model servers.

## Decision

1. **Provider-Neutral Local Backend Registry (`ai/backends.py`):**
   - Registry supports both `lmstudio` (`http://localhost:1234`) and `strata` (`http://127.0.0.1:47831`), configurable via environment variables (`GPRO_LMSTUDIO_BASE_URL`, `GPRO_STRATA_BASE_URL`) or runtime UI parameters.
   - Probes query endpoints dynamically to discover loaded models, context windows, and vision/chat capabilities.
2. **Single-Slot Concurrency Guard (SPEC §6 Rule 3):**
   - Requests use a mutex lock (`ChatClient.slot`) to prevent multiple concurrent inferences on consumer GPUs.
3. **Fail-Closed Evidence, Fail-Open UI (Graceful Degradation):**
   - If neither LM Studio nor Strata is running, the app never throws 500 errors.
   - Document intake falls back to deterministic text analysis and rule-based entity extraction.
   - Deep Research Agent falls back to deterministic gap-analysis narratives.
   - The UI surfaces offline server status cleanly rather than disabling the rest of the workspace.

## Consequences

- Full local-first AI capabilities without data exfiltration.
- Support for any vision-capable model loaded in LM Studio or Strata (e.g., Qwen2-VL, Llama 3.2-Vision).
- System remains completely usable when local AI servers are stopped.
