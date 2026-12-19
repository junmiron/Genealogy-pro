# Design

## Context

See `proposal.md` for why this change is needed. The application is a FastAPI server (`create_app` in `src/genealogy_pro/app/main.py`) that mounts the built React/Vite SPA (`web/dist`) behind a single loopback uvicorn server started by `gpro serve` (`app/serve_commands.py`, default `127.0.0.1:8765`). AI access goes through the provider-neutral client and registry in `src/genealogy_pro/ai/backends.py` (`lmstudio`, `strata`, `openai`) and `app/routes/ai.py` (`GET /api/ai/status`). The system is local-first and single-user; every deterministic surface must work with no model available. No file exists today for a desktop shell, an installer, user settings, credential storage, a managed runtime or a model catalog.

Constraints that shape the design:

- Workspace policy: packaging scripts may live under the existing `scripts/` tree; build artifacts and test output stay in `.scratch/`; no database schema change is proposed.
- Layer boundary: `ai/` imports no layer that writes to the workspace database. Settings and runtime state therefore live in `app/` or in files, not in the workspace database.
- Windows 11 x64 is the only release target. The app must not require Python, Node or uv on the target machine.
- Spike (2026-12-18, Windows 11, RTX 5090 32 GB, 125 GB RAM; full notes were kept in `.scratch/changes/add-windows-desktop-release/spike-local-ai-runtimes.md`):

| Engine | Install size | Load / first answer | Warm vision | Notes |
|---|---|---|---|---|
| llama.cpp b13465 CUDA 13.5 | 222 MB + 407 MB zips | 2.6 s ready; 70 ms text chat | 370 ms (1773 tok/s prompt, 299 tok/s decode) | `/v1/models` has `meta.n_ctx` and `capabilities`; warns without `--api-key` |
| llama.cpp b13465 Vulkan | 30 MB zip | 6.6 s ready; first chat 3.6 s (shader compile) | first 8.5 s, warm 0.26–0.57 s | iGPU listed with bogus ~100 GB shared memory; pin discrete device with `-dev` |
| LiteRT-LM 0.21.0 (`litert-lm` pip) | Python venv | `serve` ready 1.3 s; first chat 18.3 s on CPU XNNPACK; GPU `run` 32.9 s cold | 6.4 s cold (CPU) | defaults to CPU, 4096 ctx; Gemma 4 `.litertlm` and limited Qwen entries; no CLI backend selection in `serve` |

- Prior art inspected: AnythingLLM Desktop (Lemonade + llama.cpp, downloads only the hardware-specific backend, recommends models from VRAM, caps context, auto-downloads the vision projector) and Hermes Agent (`hermes_cli/local_runtime/`, MIT: `nvidia-smi` + `--list-devices` probing, pinned backend builds and model checksums, fit estimation, resumable downloads).
- Model sizes read from the Hugging Face API on 2026-12-18:

| Model | Repo | Q4_K_M | projector | total |
|---|---|---|---|---|
| Gemma 3 4B IT | `ggml-org/gemma-3-4b-it-GGUF` | 2375 MB | 812 MB | 3.2 GB |
| Qwen3-VL 4B Instruct | `unsloth/Qwen3-VL-4B-Instruct-GGUF` | 2382 MB | 800 MB | 3.2 GB |
| Qwen3-VL 8B Instruct | `unsloth/Qwen3-VL-8B-Instruct-GGUF` | 4795 MB | 1109 MB | 5.9 GB |
| Gemma 3 12B IT | `ggml-org/gemma-3-12b-it-GGUF` | 6962 MB | 815 MB | 7.8 GB |
| Gemma 3 27B IT | `ggml-org/gemma-3-27b-it-GGUF` | 15780 MB | 818 MB | 16.6 GB |
| Qwen3-VL 30B-A3B Instruct | `unsloth/Qwen3-VL-30B-A3B-Instruct-GGUF` | 17697 MB | 1037 MB | 18.3 GB |
| Qwen3-VL 32B Instruct | `unsloth/Qwen3-VL-32B-Instruct-GGUF` | 18847 MB | 1145 MB | 20.0 GB |

## Goals / Non-Goals

**Goals:**

- A per-machine Windows installer built in CI that installs into `Program Files`, creates shortcuts and an uninstaller, and starts a native WebView2 window backed by the existing loopback server.
- Writable per-user settings, library, models, runtime and logs, with the CLI/development defaults untouched.
- A first-run wizard that lets the user pick Local AI, Cloud AI or Skip with honest data-location notices, reopenable from Settings.
- A managed local engine (llama.cpp) downloaded per hardware, a small pinned Qwen/Gemma vision catalog recommended from measured VRAM, verified resumable downloads, and one supervised loopback server.
- A registered `cloud` backend whose key is DPAPI-protected and never readable back through the API.

**Non-Goals:**

- macOS/Linux installers, auto-update, MSIX/Store distribution, Windows service mode.
- Bundling the engine in the installer (kept as a per-hardware download to keep the installer small and match how AnythingLLM/Hermes ship).
- Supporting Ollama, LM Studio auto-install, custom GGUF import or LiteRT-LM as a managed engine in this change.
- Purchasing a code-signing certificate (design leaves a signing hook in CI; see Open Questions).
- Changing the database schema or any deterministic view/command.

## Decisions

### D1. Installer: Inno Setup 6 with a PyInstaller one-folder payload

- Build a PyInstaller `onedir` bundle of the app from a spec at `scripts/installer/genealogy-pro.spec`. Two executables share the folder: `gpro.exe` (console subsystem, existing CLI) and `GenealogyPro.exe` (windowed, starts the desktop shell). `web/dist` and Python 3.12 are inside the bundle; no Python, Node or uv on the target.
- Inno Setup script `scripts/installer/genealogy-pro.iss`: `PrivilegesRequired=admin`, `DefaultDirName={autopf}\Genealogy Pro`, `ArchitecturesAllowed=x64compatible`, Start Menu group, optional Desktop shortcut, uninstall entry; it only copies/removes program files and never touches user data paths. It checks for the WebView2 Evergreen runtime and, if missing, runs the Microsoft Evergreen bootstrapper bundled beside the installer.
- `scripts/installer/build.ps1` drives: `npm ci` + `npm run build` in `web/`, `uv run pyinstaller`, `ISCC /DAppVersion=<version>`, then writes the `.exe` and its SHA-256 to a local output directory (`.scratch/tmp/installer/` for local runs; CI uploads workflow artifacts).
- A new `windows-installer` job in `.github/workflows/gates.yml` on `windows-latest` runs the build after the backend and frontend gates and uploads the installer and checksum.
- Alternatives: MSIX (requires a trusted certificate, virtualizes writes, awkward for WebView2 + arbitrary model paths); WiX/MSI (more scaffolding for the same result); Electron/Tauri shell (adds a second runtime and duplicates the Python server); bundling llama.cpp in the installer (inflates the download for every user and still misses new GPUs).

### D2. Desktop shell: `gpro desktop` with pywebview and one supervised server

- New `src/genealogy_pro/app/desktop.py` and CLI command `gpro desktop`. It resolves the per-user library path and settings, builds the FastAPI app with `create_app` and the bundled `web/dist`, binds uvicorn on `127.0.0.1` with an OS-assigned free port, and opens a `pywebview` window (EdgeChromium/WebView2 backend) at that URL. `gpro serve` and its default port 8765 stay unchanged for development.
- One instance per user: a named mutex `Local\GenealogyProDesktop`; the first instance listens on a named pipe; a second launch sends `activate` and exits, and the first brings its window to the front. Closing the last window stops uvicorn and exits the process.
- The server is never exposed beyond loopback. No browser automation, remote debugging port or extra HTTP surface is added.

### D3. Per-user locations and settings store

- `app/settings.py` owns path resolution and a small JSON store at `%LOCALAPPDATA%\GenealogyPro\settings.json` (`schema: 1`, atomic write via temp file + `os.replace`):
  - `%LOCALAPPDATA%\GenealogyPro\{settings.json, logs\, models\, runtime\, cache\}` — app-owned data; never under `Program Files`.
  - Default library folder `%USERPROFILE%\Documents\Genealogy Pro\` holding `genealogy.db`, `trees/`, `media/`, `exports/`; changeable in Settings and persisted.
  - Development/CLI default `data/genealogy.db` and existing `GPRO_*` env vars are untouched. Tests point `GPRO_DESKTOP_HOME` and `GPRO_LIBRARY_DIR` at a temp directory instead of overriding real folders.
- Settings fields: `setup_choice` (`local` | `cloud` | `skip` | unset), `library_dir`, `cloud: {base_url, model, has_key}`, `local: {model_id, context}`. The API key is not in this file (see D4).

### D4. Credentials: DPAPI-protected binary file, write-only over the API

- Store the cloud API key in `%LOCALAPPDATA%\GenealogyPro\secrets.bin` encrypted with `CryptProtectData` (user scope, extra entropy constant from the app) via `ctypes` against `crypt32.dll`. No new crypto dependency and no plaintext copy; the plaintext key exists only in memory while a request is built.
- Settings API accepts an `api_key` on write and answers only `has_key: true|false`; logs and error formatting never include it. On non-Windows or when decryption fails (different user/corrupt), the key is treated as missing and the user is asked to re-enter it.
- `ai/cloud.py` (or a bearer-capable mode of `ai/openai_compatible.py`) probes the configured cloud host with the bearer header and configured model, reusing the existing `/v1/models` probe. `BACKENDS` gains `cloud` (settings-backed, `https` required except loopback) and `local` (supervisor-backed address). `Backend` grows a resolver callable for base URL so no other module branches on provider names; existing `lmstudio`/`strata`/`openai` rows and the CLI default (`strata`) are unchanged. The desktop app resolves its active backend from `GPRO_AI_BACKEND` if set, else the saved setup choice, else the existing default.

### D5. Hardware detection: `nvidia-smi` first, engine listing for other GPUs

- `ai/local_runtime/hardware.py` returns `{gpus: [{name, vendor, dedicated_vram_bytes, source}], ram_bytes}`:
  1. Run `nvidia-smi` (PATH, then `C:\Windows\System32\nvidia-smi.exe`, then `C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe`) for name, total/free VRAM and driver/CUDA version. Use its value; do not add iGPU shared memory.
  2. List display adapters from the Windows registry/WMI only to learn whether a non-NVIDIA adapter exists. When one does, download the small Vulkan engine build (~30 MB) and run `llama-server --list-devices`; use a reported device only when its memory is not shared system memory and appears discrete; this probe guards against the spike's fake 100 GB iGPU figures.
  3. RAM comes from `GlobalMemoryStatusEx`. A machine with no usable GPU is a normal CPU result, never an error.
- When no GPU driver or `nvidia-smi` is available the probe completes within a bounded timeout and never raises to the route; an unreachable driver yields the CPU state.

### D6. Managed engine: pinned llama.cpp, one backend per machine

- Pin one llama.cpp release (the spike used `b13465`; implementation records the exact release and SHA-256 of each archive in a manifest constant). Assets: `llama-<build>-bin-win-cuda-13.5-x64.zip` + `cudart-llama-bin-win-cuda-13.5-x64.zip` for NVIDIA drivers that report a CUDA 13-capable driver (`nvidia-smi`), `llama-<build>-bin-win-vulkan-x64.zip` for other discrete GPUs, and the CPU build otherwise. The CUDA download is ~630 MB, Vulkan ~30 MB; only the chosen backend is fetched and only the needed files (`llama-server.exe`, `llama-cli.exe` for device listing, DLLs) are kept.
- Install to `%LOCALAPPDATA%\GenealogyPro\runtime\llama-<build>-<backend>\` with the same staging, SHA-256 and resume rules as models (D7). If the NVIDIA driver is too old for the pinned CUDA build, the app selects Vulkan instead rather than failing.
- Alternative considered: LiteRT-LM. The spike showed it defaults to CPU, initializes its engine slowly (18 s first chat), caps default context at 4096, exposes no CLI backend selection in `serve`, and its Qwen/Gemma catalog is narrower. llama.cpp fits the OpenAI-compatible client, Qwen/Gemma GGUF availability and hardware backends better. Any future LiteRT-LM support can be added as another registered backend.

### D7. Model catalog and fit rules

- `ai/local_runtime/catalog.py` holds a code-level catalog of Qwen and Gemma vision GGUF entries only: `{id, family, display_name, repo, revision, files: [{name, role: weights|mmproj, size, sha256}], license, license_url, ctx, min_vram_gb, rank}`. Sizes and SHA-256 come from the Hugging Face tree API (LFS `oid`/`size`). Gemma entries show the Gemma Terms of Use; Qwen entries show Apache-2.0. Downloads go directly from `huggingface.co/<repo>/resolve/<revision>/<file>`; files land in `%LOCALAPPDATA%\GenealogyPro\models\<id>\`.
- Fit rule: `weights + mmproj + KV(ctx) + 1 GiB runtime margin <= usable VRAM`. Recommendation = highest-ranked entry that fits; alternatives = other entries that fit. Machine tiers:

| Usable VRAM | Default | Alternatives | Context |
|---|---|---|---|
| < 6 GB or CPU only | none (explicit CPU opt-in: Gemma 3 4B) | — | 4096 |
| 6–<9 GB | Gemma 3 4B IT | Qwen3-VL 4B | 8192 |
| 9–<12 GB | Qwen3-VL 8B Instruct | Gemma 3 4B | 8192 |
| 12–<24 GB | Gemma 3 12B IT | Qwen3-VL 8B | 16384 |
| 24+ GB | Qwen3-VL 30B-A3B Instruct | Gemma 3 27B (Qwen3-VL 32B only where the fit rule allows) | 16384 |

- The spike's 24 GB threshold for the 27B/30B class is kept rather than 20 GB: the 27B file alone is 16.6 GB and the desktop already held ~4 GB VRAM before the model loaded, so a 20 GB card cannot fit it with headroom. This matches the requested "roughly 6/9/12/20/24 GB" behavior; the 12–24 GB band gives the 12B model the larger 16k context.
- The downloader (`ai/local_runtime/downloader.py`) uses stdlib `urllib` only: HTTPS, `Range` resume into `<file>.part`, streaming SHA-256 verification, atomic rename on match, discard and report on mismatch, per-job cancellation via a thread event, free-disk-space check before starting, one active download at a time. A failed download never removes a model directory that already passed verification.

### D8. Supervision and failure states

- `ai/local_runtime/supervisor.py` owns one `llama-server.exe` child per app (`subprocess.Popen` with `CREATE_NO_WINDOW`) placed in a Windows Job Object with `KILL_ON_JOB_CLOSE`, so the child dies with the app even on abnormal exit. Launch args: `--model`, `--mmproj`, `--host 127.0.0.1`, `--port <free loopback port>`, `--api-key <random per launch>`, `-c <tier ctx>`, `-ngl 999`, `-np 1`, and `-dev Vulkan0` / `--device CUDA0` only when the build needs a device pinned. The launch key is kept in memory only; the supervisor passes it on backend requests and status never prints it.
- The port is chosen by a temporary loopback bind then released; if `llama-server` fails to bind it, the supervisor retries once on a new port, then reports failure. It never reuses an existing server on the port unless the server answers its own per-launch key.
- State machine exposed to the app: `not_installed` → `runtime_missing` → `downloading(entry, bytes, total)` → `starting` → `ready(model, ctx, vision)` → `stopped` | `failed(reason, guidance)`. Startup polls `/v1/models` with the launch key (bounded timeout); stderr is captured to `logs\runtime.log`; an OOM exit during load is reported as "model did not fit" with guidance to choose a smaller model. At most one automatic retry, no silent model/provider switch.
- The `local` backend row resolves to `http://127.0.0.1:<port>` with the supervisor's key; the existing `openai_compatible` probe demonstrates vision and context, so `/api/ai/status` and the settings screen report the managed runtime without a second code path. Runtime state is served by a new `app/routes/setup.py` and never touches the workspace database.

### D9. Setup API and UI

- `app/routes/setup.py`: `GET /api/setup/status` (choice, hardware summary, catalog with recommendations, runtime state), `PUT /api/setup/choice`, `PUT /api/setup/cloud` (write-only key; rejects non-loopback `http://`, validates key presence and reachability, never returns the key), `GET /api/setup/models`, `POST /api/setup/download` and `DELETE /api/setup/download` (model or runtime, consent required by body carrying the entry id and license acknowledgement). These routes only coordinate settings and the supervisor; they add no adjudication.
- `web/src`: a setup wizard component and a Settings AI section sharing the existing dialog primitive, i18n string catalog and fetch helpers. The shell reads `/api/setup/status` once at startup; when `setup_choice` is unset it shows Local AI / Cloud AI / Skip before the workspace. Texts for the data-location notices live in the i18n catalog (both languages).
- Local flow: show recommendation and size → user confirms → runtime download (if needed) → model download with progress/cancel → start server → `/api/ai/status` refresh. Cloud flow: base URL, model, API key → save/test → provider answer shown without key. Skip: workspace opens and Settings can reopen the wizard.

### D10. Testing and verification

- Unit/integration tests run offline with fixtures: fake `nvidia-smi`/`--list-devices` outputs (including the spike's iGPU shared-memory case), a local HTTP stub for HF downloads (Range/resume, checksum mismatch, cancel), a fake `llama-server` executable or stub process for supervision/teardown/retry, DPAPI round-trip and plaintext-absence assertions, cloud route tests that assert the key never appears in responses or logs, and frontend tests for wizard/no-choice/choice persistence and i18n.
- Compatibility with existing gates: `ai/local_runtime/` imports no writer layer; `app/routes/setup.py` follows existing route patterns; `scripts/check_workspace.py` stays clean; `openspec validate --strict` passes.
- Tier 2 gate stays `uv run python scripts/gate.py --full`; the Windows installer job additionally builds and smoke-installs/uninstalls the installer on `windows-latest` if Inno Setup can run there.

## Risks / Trade-offs

- Unsigned binaries and Smart App Control/SmartScreen → sign the installer and bundled executables when a certificate is provided (`WINDOWS_CERT_PFX` secret, `signtool` step); document the allow prompt until then.
- PyInstaller bundles trigger AV false positives and are ~100–150 MB → build onedir, pin PyInstaller, keep the smoke check on CI; if AV interference persists, Inno Setup payload can be swapped for an embedded Python distribution.
- CUDA build only works with recent drivers (13.5 runtime) → check the driver via `nvidia-smi` and fall back to Vulkan (~30 MB) or CPU.
- Model recommendations can still OOM when other apps hold VRAM → the fit rule keeps a 1 GiB margin and caps context by tier; OOM is reported with guidance and never switches models silently.
- Port race and orphan child processes → retry once on bind failure, per-launch key, Job Object kill-on-close, teardown on window close.
- Hugging Face availability/rate limits and large downloads → resumable downloads, size shown before consent, checksum verification; no mirror in this change.
- DPAPI is bound to the Windows user account → a copied settings folder on another account asks to re-enter the cloud key.
- Gemma models are under the Gemma Terms of Use, not an OSI license → wizard shows licence and requires confirmation before download.
- Cloud provider receives document content → notice shown before commit and on settings; Skip and Local remain available.

## Migration Plan

Additive change: no database migration and no change to existing CLI/development defaults. Deploying is building the new Windows installer in CI and publishing the artifact and checksum. Existing developer workflows (`uv sync`, `gpro serve`, `npm run dev`) keep working. Rollback removes the desktop command, setup routes, `cloud`/`local` backend rows, wizard UI and packaging scripts; user data under `%LOCALAPPDATA%` and `Documents\Genealogy Pro` is untouched and `settings.json` is ignored when absent.

## Open Questions

- Code-signing certificate: deferred; the CI hook is designed but whether the project provides a certificate is a human decision that does not change this design.
- Exact pinned llama.cpp build and archive checksums (implementation records the latest release matching the spike's schema and tests it against the catalog model).
