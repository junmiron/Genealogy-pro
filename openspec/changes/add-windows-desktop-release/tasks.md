# Tasks

## 1. Per-user settings, paths and credential protection

- [x] 1.1 Add `src/genealogy_pro/app/settings.py` with path resolution (`%LOCALAPPDATA%\GenealogyPro\{settings.json,logs,models,runtime,cache}`, default library `%USERPROFILE%\Documents\Genealogy Pro`, `GPRO_DESKTOP_HOME`/`GPRO_LIBRARY_DIR` test overrides) and an atomic JSON settings store (`schema: 1`, fields per D3). Verify with unit tests covering first-run creation, library change persistence, malformed-file recovery and that no path resolves under `Program Files`; confirm existing `DEFAULT_DB_PATH`/`gpro` paths are unchanged.
- [x] 1.2 Add DPAPI credential storage for the cloud API key using `ctypes`/`crypt32.dll` (`CryptProtectData`/`CryptUnprotectData`, user scope, app entropy) in a separate `secrets.bin`; on decryption failure report the key missing. Verify with unit tests: round-trip under the current user, plaintext absent from all settings/log/database bytes, corrupt blob treated as missing, and the key never exposed by any serialized settings view.
- [x] 1.3 Document the desktop locations, settings schema and credential handling in `src/genealogy_pro/app/README.md`; verify the described paths match D3 and `MANIFEST`/workspace hygiene checks (`python scripts/check_workspace.py`).

## 2. Cloud backend registration

- [x] 2.1 Extend `src/genealogy_pro/ai/openai_compatible.py` (or add `ai/cloud.py`) with bearer authorization and configured model support, and add a `cloud` backend row in `ai/backends.py` backed by per-user settings with HTTPS required outside loopback. Verify with tests: bearer header sent only to configured host, `http://` remote rejected, missing key refused, unreachable host reported as off, and existing `lmstudio`/`strata`/`openai` behavior and default backend unchanged.
- [x] 2.2 Ensure the cloud key is excluded from preflight output, status JSON, logs and error text; add tests asserting the key string never appears in `to_status` output, rendered error messages or captured logs, and that the settings view exposes only `has_key`.
- [x] 2.3 Document the `cloud` backend and its settings/env behavior in `src/genealogy_pro/ai/README.md`; verify by following the documented configuration against a local stub server (HTTPS/loopback rule as documented).

## 3. Hardware detection, model catalog and fit rules

- [x] 3.1 Add `src/genealogy_pro/ai/local_runtime/hardware.py`: `nvidia-smi` lookup (PATH plus standard install paths) returns name/VRAM/driver; Windows adapter enumeration detects non-NVIDIA GPUs; RAM via `GlobalMemoryStatusEx`; Vulkan build `--list-devices` probe for non-NVIDIA cards rejects shared-memory iGPU figures. Verify with fixtures for the spike outputs (RTX 5090 + bogus 100 GB iGPU; discrete AMD; CPU-only; `nvidia-smi` absent from PATH) and a timeout test proving detection never raises.
- [x] 3.2 Add `src/genealogy_pro/ai/local_runtime/catalog.py` with only Qwen/Gemma vision GGUF entries (repo, revision, files, byte sizes, SHA-256 from HF LFS metadata, license + URL, ctx, tier), the fit rule (weights + mmproj + KV + 1 GiB margin) and recommendation function for the D7 table. Verify with unit tests for the 6/9/12/24 GB tiers, below-smallest no-default, no-GPU state, and refusal of any model id outside catalog entries; record the pinned metadata source for each entry.
- [x] 3.3 Document the catalog, fit rule and hardware probe in `src/genealogy_pro/ai/README.md`; verify the tier table in the doc matches catalog behavior with the unit tests.

## 4. Verified resumable downloads and pinned engine assets

- [x] 4.1 Add `src/genealogy_pro/ai/local_runtime/downloader.py` (stdlib `urllib`): consent-carrying request, HTTPS source, `Range` resume to `.part`, streaming SHA-256 verify, atomic rename, mismatch discard, cancel event, free-disk-space check, one active download, never deleting an existing verified model on failure. Verify with tests against a local Range-capable HTTP stub: complete download, resume after interruption, checksum mismatch discards and reports the file name, cancel stops promptly, prior valid model survives a failed update.
- [x] 4.2 Add the pinned llama.cpp runtime manifest (build, per-backend asset URLs, SHA-256, extracted file list, minimal needed files) and backend selection (NVIDIA+CUDA-capable driver → CUDA; other discrete GPU → Vulkan; otherwise CPU; old driver falls back). Verify with unit tests for selection and that a runtime whose archive fails SHA-256 is never marked installed or executed.
- [x] 4.3 Document download locations, consent/verification behavior and runtime pinning in `src/genealogy_pro/ai/README.md`; verify described commands/fields match implementation.

## 5. Local runtime supervision and `local` backend

- [x] 5.1 Add `src/genealogy_pro/ai/local_runtime/supervisor.py`: one `llama-server` child with `CREATE_NO_WINDOW`, Job Object `KILL_ON_JOB_CLOSE`, args per D8 (`--host 127.0.0.1`, free loopback port, random per-launch `--api-key`, model, mmproj, context, device pinning), health polling via `/v1/models` with the key, single retry on bind failure or one startup failure, state machine `not_installed → runtime_missing → downloading → starting → ready → stopped/failed(reason, guidance)`, stderr to `logs\runtime.log`, OOM classified as load-fit failure with smaller-model guidance, and teardown on stop. Verify with tests using a fake `llama-server` executable/process for start/ready, key enforcement, bind retry and port change, OOM failure state, at-most-one retry, and confirmed child termination on app exit.
- [x] 5.2 Add the `local` row to `ai/backends.py` resolving to the supervisor's loopback address/key without branching outside the registry; wire the supervisor into the desktop app lifecycle and confirm `/api/ai/status` reports the loaded model, context and demonstrated vision. Verify with a stub server and integration test asserting the runtime shows through the existing preflight shape and that an unknown/live process on the port is not reused.
- [x] 5.3 Document the supervisor, process/port/key rules and failure states in `src/genealogy_pro/ai/README.md`; verify the documented state names match the supervisor and API.

## 6. Setup API routes

- [x] 6.1 Add `src/genealogy_pro/app/routes/setup.py` with the endpoints in D9 (`GET /api/setup/status`, `PUT /api/setup/choice`, `PUT /api/setup/cloud` write-only with HTTPS/key validation and reachability test, `GET /api/setup/models`, `POST/DELETE /api/setup/download` with license confirmation), wired in `app/main.py` and backed by settings/supervisor/catalog. Verify with route tests: choice persistence, cloud form validation (missing key, remote `http://`), test response contains no key, download consent required, status reports progress, and no workspace database table changes on any setup/status call.
- [x] 6.2 Update `src/genealogy_pro/app/README.md` and `src/genealogy_pro/app/routes/README.md` for the setup routes and desktop path; verify route list and descriptions match the implemented router.

## 7. First-run wizard, settings screen and desktop shell UI

- [x] 7.1 Add the setup wizard and Settings AI section in `web/src` (existing dialog primitive, i18n catalog entries in Spanish and English, accessible keyboard/focus behavior): three choices with data-location notices and model size, cloud form (masked key, no redisplay, test result), local flow with recommended model/license/size, progress and cancel, skip flow, and re-entry from Settings. Verify with Vitest component/interaction tests for first-run gating from `/api/setup/status`, each choice path, notices present before commit, no key echo, bilingual labels, and keyboard-only navigation.
- [x] 7.2 Add `src/genealogy_pro/app/desktop.py` and the `gpro desktop` command using `pywebview` (WebView2): resolve library/settings, bind uvicorn to `127.0.0.1` on a free port with bundled `web/dist`, open the native window, single-instance mutex + named pipe activation, stop the server on last-window close. Add `pywebview` to runtime dependencies and `pyinstaller` to the dev dependency group; verify with unit/integration tests for loopback-only bind, second-launch activation path, server shutdown, and `gpro serve` default 8765 remaining unchanged; record manual Windows run in the PR evidence.
- [x] 7.3 Update `README.md`, `src/genealogy_pro/app/README.md` and `CHANGELOG.md` with desktop launch, wizard and settings behavior; verify frontend `npm run lint`, `npm run test -- --run`, `npm run build` pass and docs match the shipped UI strings.

## 8. Windows build, installer and CI

- [x] 8.1 Add `scripts/installer/genealogy-pro.spec` (PyInstaller onedir: `gpro.exe` console + `GenealogyPro.exe` windowed, bundled `web/dist`, hidden imports verified by a frozen-app smoke run) and `scripts/installer/genealogy-pro.iss` (per-machine `Program Files`, shortcuts, uninstall entry, WebView2 runtime check with Evergreen bootstrapper, no user-data writes). Verify by building locally on Windows and launching the uninstalled payload: window opens, book/db/export round-trip works, no data created under `Program Files`.
- [ ] 8.2 Add `scripts/installer/build.ps1` producing `GenealogyPro-Setup-<version>-x64.exe` and its SHA-256 into an output directory (`.scratch/tmp/installer/` locally), with an optional `signtool` step when `WINDOWS_CERT_PFX` is provided. Verify by running the script on Windows and checking the artifact and `.sha256` exist with matching hash and version.
- [x] 8.3 Add the `windows-installer` CI job to `.github/workflows/gates.yml` (after backend/frontend gates) running the build and uploading installer + checksum as artifacts. Verify with a workflow lint/dry check (`actionlint` if available or YAML parse + job commands locally where possible).
- [x] 8.4 Document installation, upgrade/uninstall, shortcuts, signing hook and artifact locations in `README.md` and `CHANGELOG.md`; verify the documented build command and paths match `build.ps1`/workflow.

## 9. Integration verification

- [ ] 9.1 Run `uv run python scripts/gate.py --full` and record command, exit code and counts in the PR evidence; confirm new modules respect layer boundaries (`tests/unit/test_layering.py`) and coverage floors.
- [x] 9.2 Run frontend `npm run lint`, `npm run test -- --run` and `npm run build` in `web/` plus `python scripts/check_workspace.py` and `openspec validate add-windows-desktop-release --strict`; record each exit code.
- [ ] 9.3 Exercise the built installer end to end on Windows: fresh install, first-run wizard (Skip, Cloud against a stub, Local with download + vision preflight), second-launch activation, upgrade preserving the library, and uninstall leaving user data; record results in the PR evidence and clean `.scratch/tmp/`.

## Workflow follow-up

- Archive the change with the OpenSpec archive command only after the human has reviewed the Tier 2 evidence above.
- Delete `.scratch/changes/add-windows-desktop-release/` after the change is archived.
