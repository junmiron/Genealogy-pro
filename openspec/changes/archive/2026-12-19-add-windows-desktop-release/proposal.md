# Proposal

## Why

Genealogy Pro only runs from a development checkout: a researcher must install Python 3.12 and uv, run `uv sync`, build the SPA with npm, and start `gpro serve` in a terminal. There is no Windows installer, no Start Menu or desktop entry, and no app window, so the project cannot be released as a normal Windows 11 application. AI setup has the same gap: the app can probe an already-running LM Studio, Strata or plain OpenAI-compatible server, but a new user has no guided way to choose between a cloud provider and local inference, no place to enter or protect an API key, and no way to obtain and run a local model without first installing another application.

A spike (2026-12-18, RTX 5090, Windows 11) confirmed that llama.cpp is a practical engine to ship for this: a single pinned release provides a loopback OpenAI-compatible server, loads a vision-capable Qwen/Gemma GGUF in about 2.6 s on CUDA, and answers a vision request in about 370 ms. LiteRT-LM now also has an OpenAI-compatible server and Qwen/Gemma files, but on Windows it defaults to CPU, starts at a 4096-token context and took ~18 s for its first response. AnythingLLM (Lemonade + llama.cpp) and Hermes Agent (MIT, `hermes_cli/local_runtime/`) already implement the surrounding pattern: install only the backend the machine can use, detect VRAM, recommend a model from a pinned catalog, resume downloads, and supervise one model at a time.

## What Changes

- **Windows installer and desktop shell**: an Inno Setup installer installs a self-contained build (no Python, Node or uv required on the target machine) per-machine into `C:\Program Files\Genealogy Pro`, adds Start Menu/Desktop shortcuts and an uninstall entry, and requires UAC elevation. The app opens in a native WebView2 window (`gpro desktop`) serving the existing loopback FastAPI app; one instance per user, and closing the window stops the server.
- **Per-user data and settings**: the installed app never writes under Program Files. Config, models, managed runtime and logs live under `%LOCALAPPDATA%\GenealogyPro`; the database, trees and exports default to `%USERPROFILE%\Documents\Genealogy Pro` (overridable). The existing `gpro` CLI and dev default `data/genealogy.db` stay unchanged.
- **First-run AI setup**: on first launch a wizard asks how the researcher wants to use AI — **Cloud** (OpenAI-compatible base URL, API key, model, with a plain-language notice that prompts, documents, images and derived text are sent to that host), **Local** (detect GPU/VRAM, show the recommended Qwen/Gemma model and its size/licence, download only after the user confirms, with a notice that inference stays on this device after the download), or **Skip** (every deterministic feature keeps working). The choice is persisted and editable later in Settings.
- **Cloud provider backend**: a registered `cloud` OpenAI-compatible backend with a per-install base URL, model and API key, sent as a bearer header only to that host. The key is stored protected with Windows DPAPI and is never returned by an API or written to logs.
- **Managed local AI runtime**: a pinned llama.cpp build (SHA-256 verified) selected for detected hardware — CUDA for NVIDIA cards on a supported driver, Vulkan otherwise on a GPU, CPU with no GPU. Hardware detection uses `nvidia-smi` where present and otherwise the engine's `--list-devices`, ignoring shared-memory iGPU figures. The small catalog is restricted to vision-capable Qwen and Gemma GGUF models (4B, 8B, 12B, 27B/30B-A3B, 32B) graded by VRAM, with a fit table and explicit download progress, resume and cancel. The app supervises one llama-server on 127.0.0.1 with a per-launch API key, stops it with the app, and reports failures (e.g. out of memory) honestly without disabling deterministic features.
- **Packaging and release**: build scripts live under the existing `scripts/` tree (`scripts/installer/`), the Windows build runs in CI and produces the installer `.exe` plus SHA-256 as release artifacts. Code signing is called out as an open decision: without an Authenticode certificate, SmartScreen and Windows 11 Smart App Control can block the app and the bundled engine.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `app-shell-ui`: adds the Windows installer and native window, writable per-user locations for data and settings, and the first-run setup wizard (plus re-entry from Settings).
- `model-bridge`: adds the user-configured cloud provider with protected credentials, hardware detection, the Qwen/Gemma model catalog, verified/resumable downloads, and supervision of the managed loopback llama.cpp runtime.

## Impact

- **New code**: `src/genealogy_pro/app/desktop.py`, `src/genealogy_pro/app/settings.py`, `src/genealogy_pro/app/routes/setup.py`, `src/genealogy_pro/ai/local_runtime/` (hardware probe, catalog, downloader, supervisor); `scripts/installer/` (Inno Setup script, PyInstaller spec, build script); onboarding/settings components in `web/src`; Windows build job in `.github/workflows`.
- **Modified code**: `ai/backends.py` (+ `cloud`, + `local` rows), `ai/openai_compatible.py` (bearer auth and configured model), `app/main.py`, `app/cli.py` (`gpro desktop`), `app/routes/ai.py` (runtime state), `web/src` shell, `src/genealogy_pro/app/README.md`, `src/genealogy_pro/ai/README.md`, `README.md`, `CHANGELOG.md`.
- **Dependencies**: `pywebview` runtime dependency for the native window (WebView2 runtime is present on Windows 11); `pyinstaller` as a build/dev dependency. No database schema change and no migration.
- **Packaging/CI**: new Windows installer build; `.gitignore` may need installer output paths under `.scratch/`; the 4 capsule invariants (loopback-only server, no AI writes to conclusions, deterministic core unaffected, no fabricated citations) are preserved.
- **Out of scope**: macOS/Linux packaging, auto-update, custom GGUF import outside the Qwen/Gemma catalog, LiteRT-LM/Ollama/LM Studio auto-install, and purchasing a code-signing certificate (human decision).
