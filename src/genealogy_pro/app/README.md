# app

## Overview
`genealogy_pro.app` is the application layer: CLI commands, FastAPI app/routes/schemas/deps, report/tree/chain/conflict/coverage views, document intake, AI/research/retrieval command wiring, and tree authoring/export helpers. It connects domain/storage/evidence/provider services to user-facing interfaces.

## Interface
- CLI entry: `cli.py` (`main`/command handlers) and command modules (`*_commands.py`) for DB, import/export, GEDCOM, tree, review, conflicts, coverage, privacy, report, archive, research, retrieval, AI, capture, merge, pack, serve, transcribe, and `desktop` (`gpro desktop [--web-dir PATH]`). [`cli.py:*`, `desktop.py:*`]
- Desktop shell and per-user state: `desktop.py` (`run_desktop`, `DesktopServer`, instance guard), `settings.py` (`SettingsStore`, `desktop_home`, `default_library_dir`, `desktop_backend_name`, `install_ai_bridges`), `credentials.py` (Windows DPAPI protect/unprotect). [`desktop.py:*`, `settings.py:*`, `credentials.py:*`]
- FastAPI app: `main.py` (`create_app`), `deps.py` (DB/connection dependencies), `schemas.py`, `errors.py`, `exit_codes.py`. [`main.py:*`, `deps.py:*`, `schemas.py:*`]
- API routes (`routes/*`): AI, chain, conflicts, coverage, custom sources, discovery, document intake, export, GEDCOM ops, GraphRAG, identity, map view, report, research agent/plan, review, tree, tree mutations, workspace. [`routes/*.py`]
- Views/services: `tree_view.py`, `chain_view.py`, `coverage_view.py`, `conflict_view.py`, `report_view.py`, `person_page.py`, `export_view.py`, `data_export.py`, `document_intake.py`, `tree_authoring.py`, `draft_package.py`, `erasure.py`, `privacy_view.py`. [`*.py`]

## Invariants
- Routes/commands delegate domain logic to storage/evidence/retrieval/providers modules; this layer handles I/O, validation, and response/CLI formatting. [`cli.py:*`, `main.py:*`, `routes/*`]
- DB connections are provided per request/command context (see deps/engine usage). [`deps.py:*`, `main.py:*`]
- Error/exit-code mapping is centralized (`errors.py`, `exit_codes.py`). [`errors.py:*`, `exit_codes.py:*`]
- The desktop shell opens the same FastAPI app on a free `127.0.0.1` port, keeps one instance per user (Windows named mutex `Local\GenealogyProDesktop` + named-pipe activation; POSIX socket guard on Linux/dev), and stops uvicorn plus the managed AI runtime on last-window close (Windows) or process termination (Linux). On Windows it opens a native WebView2 window; on Linux it opens the workspace URL in the default browser and waits until `SIGINT`/`SIGTERM`. [`desktop.py:*`]
- The desktop backend resolves `GPRO_AI_BACKEND` first, then a saved `local`/`cloud` setup choice, then the existing default (`strata`); `gpro serve` and its default `127.0.0.1:8765` are unchanged. [`settings.py:desktop_backend_name`, `desktop.py:build_desktop_app`]
- The cloud API key is never stored in `settings.json` or the workspace database; settings serialization only exposes `cloud.has_key`. [`credentials.py:*`, `settings.py:*`]

## Side Effects
- Reads/writes workspace SQLite databases and media/export/report files. [`deps.py:*`, `document_intake.py:*`, `data_export.py:*`]
- Serves HTTP API (FastAPI/uvicorn) and CLI output. [`main.py:*`, `serve_commands.py:*`, `cli.py:*`]
- May invoke local AI backends, provider HTTP calls, and file import/export operations through delegated services. [`ai_commands.py:*`, `document_intake.py:*`, `gedcom_commands.py:*`]

## Verification
- Run: `pytest`

## Desktop locations, settings and credentials

`gpro desktop` (and the installed `GenealogyPro.exe`) stores app-owned data per user, never under `Program Files`:

| Path | Contents |
|---|---|
| `%LOCALAPPDATA%\GenealogyPro\` | App home (`GPRO_DESKTOP_HOME` overrides in tests/dev) |
| `...\settings.json` | Atomic JSON settings document, `schema: 1` |
| `...\secrets.bin` | DPAPI-protected cloud API key (user scope, app entropy) |
| `...\logs\` | `runtime.log` from the managed `llama-server` and desktop logs |
| `...\models\` | Verified GGUF model files under `models\<entry-id>\` |
| `...\runtime\` | Verified pinned llama.cpp build folders |
| `...\cache\` | Partial/staged download files |
| `%USERPROFILE%\Documents\Genealogy Pro\` | Default library (`GPRO_LIBRARY_DIR` overrides): `genealogy.db`, `trees\`, `media\`, `exports\` |

`settings.json` fields: `setup_choice` (`"local"` | `"cloud"` | `"skip"` | null), `library_dir` (path or null), `cloud: {base_url, model}`, `local: {model_id, context}`. A damaged or malformed file is kept for inspection and recovered to defaults; a library change is persisted atomically via a temp file + `os.replace`. Existing CLI/development defaults (`data/genealogy.db`, `gpro serve` on `127.0.0.1:8765`) are untouched because `SettingsStore` is only used by the desktop path.

On Windows the cloud API key is encrypted with DPAPI (`CryptProtectData` / `CryptUnprotectData` via `ctypes`/`crypt32.dll`) into `secrets.bin`; the plaintext exists only in memory. On Linux the key is written atomically to `~/.local/share/GenealogyPro/secrets.bin` with mode `0600` (readable only by the current user); that protection is filesystem permissions, not encryption. A corrupt blob or a blob from another user is treated as a missing key (the user is asked to re-enter it). The key never appears in `settings.json`, the database, logs, API responses or error text; the settings view exposes only `has_key`. Linux per-user folders mirror Windows: `~/.local/share/GenealogyPro/` and `~/Documents/Genealogy Pro/`, with `GPRO_DESKTOP_HOME` and `GPRO_LIBRARY_DIR` overrides.

## Setup routes and desktop wiring

The desktop app passes `build_setup_router(...)` and `desktop_backend_name` into `create_app`. The setup router (`routes/setup.py`) serves `GET /api/setup/status`, `PUT /api/setup/choice`, `PUT /api/setup/cloud`, `GET /api/setup/models`, and `POST`/`DELETE /api/setup/download`. These routes coordinate settings, hardware detection, the model catalog and the local runtime supervisor; they never write to the workspace database. The setup choice is persisted only after a choice is committed, and a download requires the licence acknowledgement in its request body.
