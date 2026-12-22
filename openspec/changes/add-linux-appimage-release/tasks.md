# Tasks

## 1. Linux cloud credentials and desktop behavior

- [ ] 1.1 Update `src/genealogy_pro/app/credentials.py` so non-Windows `protect_secret`/`unprotect_secret` store and read the UTF-8 key bytes, and `SettingsStore._write_key` writes `secrets.bin` with mode `0600` on non-Windows; verify with updated `tests/unit/app/test_desktop_credentials.py` (round-trip, mode `0600`, corrupt blob still treated as missing) and `tests/unit/app/test_desktop_settings.py`.
- [ ] 1.2 Add `BrowserWindow` in `src/genealogy_pro/app/desktop.py` (SIGINT/SIGTERM wait, `webbrowser.open`, `focus` reopens) and make `build_window` choose `pywebview` on Windows and the browser elsewhere; verify with unit tests for browser open/focus/signal stop and existing desktop tests passing.
- [ ] 1.3 Update `src/genealogy_pro/app/README.md` desktop/credential notes for Linux (browser launch, mode `0600` user-only file, per-user folders) and verify the documented paths match code.

## 2. Linux managed local AI

- [ ] 2.1 Add Linux pinned runtime builds to `src/genealogy_pro/ai/local_runtime/runtime.py` (same `b13465` release, Linux tar.gz assets, platform-aware `build_for`, `installed_executable` and tar/zip extraction keeping `llama-server`, `llama-cli`, `lib*.so*` with executable bits); verify with tests in `tests/unit/ai/test_local_runtime_runtime.py` (manifest URLs/checksums, Linux extraction, traversal rejection, Windows behavior unchanged) and make existing tests platform-aware.
- [ ] 2.2 Add Linux hardware detection in `src/genealogy_pro/ai/local_runtime/hardware.py` (`/sys/class/drm` vendor + `mem_info_vram_total` with injectable root, nvidia-smi first, unknown skipped); verify with Linux fixture tests in `tests/unit/ai/test_local_runtime_hardware.py`.
- [ ] 2.3 Update `src/genealogy_pro/ai/README.md` for Linux runtime archives and hardware probing, and verify the documented assets match `runtime.py`.
- [ ] 2.4 Confirm supervisor tests cover the non-Windows executable name and process teardown (update `tests/unit/ai/test_local_runtime_supervisor.py` and `tests/unit/app/test_desktop.py` to use the platform executable name); run `uv run pytest tests/unit/ai/test_local_runtime_supervisor.py`.

## 3. Linux AppImage packaging

- [ ] 3.1 Add `scripts/installer/genealogy-pro-linux.spec` (PyInstaller onedir: `gpro` + `GenealogyPro`, `web/dist`, migrations, no `webview` hidden imports) and `scripts/installer/genealogy-pro.png` + `scripts/installer/genealogy-pro.desktop`; verify locally on Windows only by syntax/spec review and in CI by `linux-appimage` build.
- [ ] 3.2 Add `scripts/installer/build-appimage.sh` (frontend build, PyInstaller, AppDir with `AppRun`/`gpro` passthrough, pinned appimagetool 1.9.1 SHA-256, AppImage + `.sha256` output under `.scratch/tmp/installer/`); verify in CI: AppImage exists, extracts, and `AppRun gpro --help` and `db init` succeed.
- [ ] 3.3 Add the `linux-appimage` job to `.github/workflows/gates.yml` (needs backend + frontend, uploads AppImage + checksum); verify with YAML parse and the CI run.

## 4. Release automation and release

- [ ] 4.1 Add the tag-gated `release` job to `.github/workflows/gates.yml` (`needs` all gate and build jobs, `permissions: contents: write`, tag/version check, `SHA256SUMS`, `gh release create` with installer, AppImage and checksums); verify with YAML parse and the CI tag run.
- [ ] 4.2 Document the Linux AppImage install, CLI passthrough, data locations, cloud-key caveat and release process in `README.md` and `CHANGELOG.md`; verify the documented artifact names match the build scripts.
- [ ] 4.3 Run static checks (`ruff`, `mypy`, `openspec validate add-linux-appimage-release --strict`, `python scripts/check_workspace.py --strict`) and targeted tests, then the Tier 2 gate; record commands and results.
- [ ] 4.4 Commit the change on `main`, push it, wait for the CI gates (including `windows-installer` and `linux-appimage`) to pass, then tag `v0.1.0` and push the tag; verify the GitHub Release has both artifacts and `.sha256` files.

## Workflow follow-up

- Archive the change with the OpenSpec archive command only after the human has reviewed the Tier 2 evidence and the published release.
- Delete `.scratch/changes/add-linux-appimage-release/` after the change is archived.
