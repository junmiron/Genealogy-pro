# ai

## Overview
`genealogy_pro.ai` contains local-AI integration used by Genealogy Pro: backend resolution/preflight, LM Studio/Strata clients, transcription, extraction, narrative drafting, and a read-only DB guard for AI-facing operations.

## Interface
- Backend selection: `Backend`, `resolve_backend`, `backend_from_env`, `preflight_for`; registered rows `lmstudio`, `strata`, `openai`, `cloud`, `local`; the generic OpenAI-compatible probe is `openai_compatible.preflight`. [`backends.py:*`, `openai_compatible.py:preflight`]
- Cloud provider: `CloudConfig`, `load_config`, `validate_config`, `preflight`, `base_url_from_sources`, `set_settings_reader`, `GPRO_CLOUD_BASE_URL`/`GPRO_CLOUD_MODEL`/`GPRO_CLOUD_API_KEY`. [`cloud.py:*`]
- Managed local runtime: hardware probe (`local_runtime/hardware.py`), Qwen/Gemma catalog and fit tiers (`local_runtime/catalog.py`), resumable verified downloader (`local_runtime/downloader.py`), pinned llama.cpp manifest and backend selection (`local_runtime/runtime.py`), process supervisor (`local_runtime/supervisor.py`).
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
- The cloud backend sends the key only as a bearer header to the configured host; non-loopback URLs must be HTTPS, and the key never appears in preflight/status/log output. [`cloud.py:validate_config`, `cloud.py:preflight`]
- Local runtime status is a state machine, not an exception: `not_installed`, `runtime_missing`, `downloading`, `starting`, `ready`, `stopped`, `failed` with reason and guidance. [`supervisor.py:*`]
- The managed engine binds `127.0.0.1` only, requires its per-launch `--api-key`, and never trusts an unknown process already holding a port. [`supervisor.py:build_command`, `supervisor.py:LocalSupervisor`]

## Side Effects
- May make local HTTP calls to AI backends (LM Studio/Strata). [`lmstudio.py:HttpTransport`, `strata.py:preflight`]
- Reads image/text inputs for transcription/extraction; no direct source-tree production writes. [`transcription.py:transcribe_page`, `extraction.py:extract_record`]
- `RecordingTransport`/fixtures may read/write fixture data when used by tests/tools. [`lmstudio.py:RecordingTransport`, `lmstudio.py:FixtureTransport`]

## Verification
- Run: `pytest`

## Cloud backend

The `cloud` row in `ai/backends.py` reads a user-configured OpenAI-compatible provider. Settings live in per-user settings (base URL and model) plus the protected key file `secrets.bin` (DPAPI-encrypted on Windows; mode `0600` user-only file on Linux, not encrypted); environment variables `GPRO_CLOUD_BASE_URL`, `GPRO_CLOUD_MODEL` and `GPRO_CLOUD_API_KEY` override them for tests and CLI use. `GPRO_AI_BACKEND=cloud` selects it explicitly; `DEFAULT_BACKEND` remains `strata`, and the desktop app chooses `GPRO_AI_BACKEND` if set, otherwise the saved setup choice, otherwise the existing default.

- `load_config` reads the environment first, then the per-user settings reader registered by `app.settings.install_ai_bridges()` (so `ai/` never imports `app/`).
- `validate_config` refuses a missing base URL, model or key and refuses `http://` on any non-loopback host (`localhost`, `127.0.0.1`, `::1` are the only loopback exceptions).
- `preflight` probes `/v1/models` with `Authorization: Bearer <key>` against that configured host only; an unreachable provider is reported as off with a reason and guidance, never as an exception. The key is write-only: status and settings views expose only `has_key`, and error text/logs never include it.

## Hardware detection

`local_runtime/hardware.py` probes usable inference hardware without raising to the route:

- NVIDIA: runs `nvidia-smi` from `PATH` and standard install locations (`C:\Windows\System32\nvidia-smi.exe`, `C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe`) for adapter name, dedicated/free VRAM, driver and CUDA version.
- Non-NVIDIA discrete GPUs on Windows: adapter enumeration identifies the candidate, then the pinned Vulkan build's `llama-server --list-devices` is probed; shared-memory integrated-GPU figures are rejected rather than reported as dedicated VRAM.
- Non-NVIDIA GPUs on Linux: `linux_sysfs_gpus` reads `/sys/class/drm/card*/device/vendor` and `mem_info_vram_total`; cards whose driver exposes no readable VRAM attribute are skipped rather than guessed, and the result degrades to CPU.
- System RAM comes from `GlobalMemoryStatusEx` on Windows and `os.sysconf` on Linux; no usable GPU is a normal CPU state, not an error. Probes use bounded timeouts so detection never hangs the setup route.

## Local model catalog, fit rule and tiers

`local_runtime/catalog.py` lists only Qwen and Gemma vision-capable GGUF entries, each pinning repository, revision, file names, exact byte sizes and LFS SHA-256, licence name/URL, context and rank. Metadata was read from the Hugging Face tree API on 2026-12-18; downloads resolve to `https://huggingface.co/<repo>/resolve/<revision>/<file>`.

The fit rule is `weights + mmproj + KV(context) + 1 GiB margin <= usable VRAM`. Recommendation picks at most one default and fitting alternatives in the detected VRAM band:

| Usable VRAM | Default | Alternatives | Context |
|---|---|---|---|
| < 6 GB or CPU only | none (explicit CPU opt-in: Gemma 3 4B) | — | 4096 |
| 6–<9 GB | Gemma 3 4B IT | Qwen3-VL 4B Instruct | 8192 |
| 9–<12 GB | Qwen3-VL 8B Instruct | Gemma 3 4B IT | 8192 |
| 12–<24 GB | Gemma 3 12B IT | Qwen3-VL 8B Instruct | 16384 |
| 24+ GB | Qwen3-VL 30B-A3B Instruct | Gemma 3 27B IT (Qwen3-VL 32B only where the fit rule allows) | 16384 |

Other catalog entries that fit in the band are listed as alternatives. A model id outside the catalog is refused by `get_entry`; it is never downloaded.

## Downloads and pinned runtime

`local_runtime/downloader.py` uses only the standard library: HTTPS sources, consent-carrying specs, `Range` resume into `<file>.part` in the per-user cache, streaming SHA-256 over every file, atomic rename after verification, discard + failure naming the file on mismatch, a cancel event checked during transfer, a free-disk-space check before starting, and one active download at a time. A failed download never deletes or replaces an existing verified model directory. Models land in `%LOCALAPPDATA%\GenealogyPro\models\<entry-id>\` (or under `GPRO_DESKTOP_HOME` when set).

`local_runtime/runtime.py` pins llama.cpp build `b13465` by release URL and SHA-256 per archive: `RUNTIME_BUILDS` holds the Windows `bin-win-*` zip archives and `RUNTIME_BUILDS_LINUX` the Ubuntu `bin-ubuntu-*` tar.gz archives (CUDA 13.5 plus `cudart`, Vulkan, CPU), selected by platform. Backend selection downloads only the needed build: CUDA 13.5 when the NVIDIA driver reports CUDA major >= 13, Vulkan for other discrete GPUs, CPU otherwise. Archives install to `%LOCALAPPDATA%\GenealogyPro\runtime\llama-<build>-<backend>` on Windows and `~/.local/share/GenealogyPro/runtime/llama-<build>-<backend>` on Linux; only the server/CLI executables and required DLLs or `lib*.so*` libraries are extracted, and the Linux binaries are marked executable. `executable_name()` returns `llama-server.exe` on Windows and `llama-server` elsewhere. A runtime whose archive fails SHA-256 is never marked installed or executed.

## Managed server supervisor

`local_runtime/supervisor.py` owns one `llama-server` child per app:

- Launched with `CREATE_NO_WINDOW` and placed in a Job Object with `KILL_ON_JOB_CLOSE` on Windows, so the child dies with the app; on Linux teardown terminates the child process directly. Teardown releases the port on both platforms.
- Arguments: `--host 127.0.0.1`, an OS-assigned free loopback port, a random per-launch `--api-key`, the selected model weights and `--mmproj`, the tier context, `-ngl 999`, `-np 1`, and device pinning for the installed Vulkan/CUDA build.
- Readiness polls `/v1/models` with the launch key; stderr is captured to `%LOCALAPPDATA%\GenealogyPro\logs\runtime.log`. The launch key lives in memory only and is passed to backend requests, never printed in status.
- A bind failure or one startup failure is retried once (on a fresh port when the port was the problem); OOM exits are classified as a model-does-not-fit failure with smaller-model guidance. State names match the API: `not_installed`, `runtime_missing`, `downloading`, `starting`, `ready`, `stopped`, `failed` (with `reason` and `guidance`).
- The `local` backend row resolves to the supervisor's `http://127.0.0.1:<port>` with its launch key; preflight through the existing OpenAI-compatible probe reports the loaded model, context and demonstrated vision. An unknown process already on a port is not reused.
