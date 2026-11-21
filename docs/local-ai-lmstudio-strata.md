# Local AI Engines: LM Studio & Strata Integration

## Overview

Genealogy Pro operates 100% local-first. It includes native integration for local Large Language Models (LLM) and Vision-Language Models (VLM) via OpenAI-compatible API bridges.

All AI features are **strictly optional**. The application functions completely with zero degradation if neither engine is running.

---

## Supported Local Engines

### 1. LM Studio
- **Default Base URL:** `http://localhost:1234`
- **Environment Variable:** `GPRO_LMSTUDIO_BASE_URL`
- **Setup:**
  1. Open LM Studio.
  2. Download/load a model (e.g. `Qwen2-VL-7B` for vision or `Llama-3.1-8B-Instruct` for text).
  3. Navigate to the **Developer / Local Server** tab and click **Start Server**.
  4. Ensure port `1234` is exposed and CORS is enabled if needed.

### 2. Strata
- **Default Base URL:** `http://127.0.0.1:47831`
- **Environment Variable:** `GPRO_STRATA_BASE_URL`
- **Setup:**
  1. Launch the Strata inference daemon.
  2. Load the desired model.
  3. Strata is probed directly via its local endpoint with zero extra configuration.

---

## Architectural Safeguards

1. **Single-Slot Mutual Exclusion (SPEC §6 Rule 3):**
   - Inferences are protected by a threading mutex (`ChatClient.slot`). Local consumer GPUs are never overwhelmed with parallel requests.
2. **Context Budgeting (SPEC §6 Rule 4):**
   - Context lengths are dynamically discovered from server preflights and budgeted with dedicated response reserves.
3. **The Proof Gate is Non-Negotiable:**
   - The LLM transcribes, extracts, and suggests; it **never** decides proof. Only the deterministic mathematical rule engine assigns `PROVEN` status.
4. **Graceful Degradation (SPEC §14 Acceptance 7):**
   - When an AI server is offline, the status endpoint answers with what is missing and guidance on how to enable it.
   - Deep research synthesizes standard rule-based strategies.
   - Document intake performs deterministic text and layout parsing.
