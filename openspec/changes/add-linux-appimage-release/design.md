# Design

## Context

See `proposal.md` for why. Today `scripts/installer/` only builds Windows artifacts: `genealogy-pro.spec` (PyInstaller onedir with `gpro.exe` and `GenealogyPro.exe`), `genealogy-pro.iss` (Inno Setup 6) and `build.ps1`. `.github/workflows/gates.yml` runs backend, frontend, acceptance, browser and `windows-installer` jobs but has no Linux build and no release job; the repository has no tags or releases. `app/desktop.py` opens `pywebview` unconditionally, `pywebview` is declared for `sys_platform == 'win32'` only, `app/credentials.py` raises `CredentialError` off Windows, `ai/local_runtime/runtime.py` only lists `bin-win-*` zip archives and expects `llama-server.exe` and `.dll` files, and `ai/local_runtime/hardware.py` only discovers non-NVIDIA cards through the Windows registry/PowerShell.

Constraints:

- AppImage build happens on Ubuntu CI; the Windows host cannot run appimagetool. The Docker daemon and WSL distro on this machine are not running, so Linux verification comes from the CI job.
- The AppImage must not require FUSE on the build runner; `APPIMAGE_EXTRACT_AND_RUN=1` runs `appimagetool` without mounting.
- The pinned llama.cpp release `b13465` is the same for both platforms; Linux assets are `.tar.gz`, Windows assets are `.zip`. Their URLs, sizes and SHA-256 were read from the GitHub release API on 2026-12-23.
- The release is `v0.1.0` (current `pyproject.toml`, `web/package.json`, `__version__`). Publishing a GitHub Release is outward-facing and was explicitly confirmed.

## Goals / Non-Goals

**Goals:**

- Build a self-contained x86_64 Linux AppImage and upload it (plus `.sha256`) from CI on every push, alongside the Windows installer.
- On Linux, launch the workspace from the AppImage by opening the default browser, keeping the CLI available through the same AppImage.
- Make Cloud AI key storage and the managed llama.cpp local runtime work on Linux with pinned, verified assets.
- Publish both artifacts and their checksums from a `v*` tag after the gates pass.

**Non-Goals:**

- Bundling WebKit2GTK or Qt WebEngine into the AppImage; Linux uses the system browser.
- Encrypting the Linux cloud key with a secret service (GNOME Keyring/KWallet) or adding a `keyring` dependency.
- Linux ARM64 or macOS builds; Windows code-signing certificate.
- Auto-update, package repository integration or `apt`/Flatpak packaging.

## Decisions

### D1. Linux AppImage: PyInstaller onedir + AppDir + appimagetool

- Add `scripts/installer/genealogy-pro-linux.spec`: same Analysis/excludes as the Windows spec, producing `gpro` and `GenealogyPro` in a `GenealogyPro` onedir folder, bundling `web/dist` and `genealogy_pro/storage/migrations`. It omits `webview` hidden imports because `pywebview` is a Windows-only dependency.
- Add `scripts/installer/build-appimage.sh`: sets `TMPDIR`/caches under `.scratch`, runs `npm ci && npm run build`, `uv sync --group dev`, `uv run pyinstaller ... --workpath .scratch/tmp/pyinstaller-linux/build --distpath .scratch/tmp/pyinstaller-linux/dist`, builds an AppDir (`usr/lib/genealogy-pro/` payload, `usr/bin/GenealogyPro` and `usr/bin/gpro` wrapper scripts, `genealogy-pro.desktop`, 256×256 `genealogy-pro.png`, `.DirIcon`, root `AppRun`), runs pinned `appimagetool-x86_64.AppImage` 1.9.1 (SHA-256 `ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0`, cached under `.scratch/cache/appimage`) with `APPIMAGE_EXTRACT_AND_RUN=1` and `--no-appstream`, then writes `GenealogyPro-<version>-x86_64.AppImage` and its `.sha256`.
- `AppRun` dispatches `gpro ...` to the bundled CLI and everything else to the desktop executable. The `.desktop` entry runs `GenealogyPro` with `Terminal=false`, `Icon=genealogy-pro`.
- Alternatives: bundling GTK/WebKit2GTK or Qt WebEngine (hundreds of MB, sandbox and glibc fragility in AppImages) rejected; `linuxdeploy` only reassembles the same PyInstaller payload with extra download.

### D2. Linux desktop window opens the system browser

- `app/desktop.py` keeps `_PyWebviewWindow` on Windows. `build_window` returns a `BrowserWindow` on other platforms: `show()` installs SIGINT/SIGTERM handlers, opens the URL through `webbrowser.open`, prints the workspace URL, and waits until a signal or `stop()` sets its event; `focus()` reopens the URL. The server still uses the single-instance POSIX guard, so a second launch sends `activate` and exits.
- `run_desktop`'s existing window protocol (`show`, `focus`) is unchanged, so tests keep injecting window factories; `BrowserWindow` takes an injectable `open_browser` callable for tests.
- Trade-off: closing a browser tab cannot stop the server; the user stops it with SIGTERM/Ctrl-C or by closing the launching terminal, and the browser is reopened from the same instance on a second launch.

### D3. Linux cloud key: user-only `secrets.bin` (mode 0600), not encrypted

- On non-Windows, `credentials.protect_secret` returns the UTF-8 secret bytes and `unprotect_secret` decodes them; `SettingsStore._write_key` writes the temp file and sets mode `0600` before the atomic rename, so `secrets.bin` is never world-readable. Windows DPAPI code is unchanged.
- The docs and spec state that Linux protection is filesystem permissions, not encryption; the key still never appears in `settings.json`, logs, API responses or the workspace database. Alternative: `keyring` + Secret Service (new dependencies and a DBus daemon not guaranteed for every session) deferred.

### D4. Linux managed runtime: same llama.cpp release, Linux archives

- `runtime.py` keeps `RUNTIME_BUILDS` for Windows and adds `RUNTIME_BUILDS_LINUX` for Linux, both pinned to `b13465`:
  - CPU: `llama-b13465-bin-ubuntu-x64.tar.gz` (24,774,780 bytes, `9e3aa2bfe94f6c991dda3ad4b1f5b4b73cec563123eb9b0a67d2bd0e5012d096`)
  - Vulkan: `llama-b13465-bin-ubuntu-vulkan-x64.tar.gz` (29,342,044 bytes, `c47129c62dbf55a860acd0e4bb0414fbe557d4998f0a0b74b1f5ba70fd71bb53`)
  - CUDA 13.5: `llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz` (230,952,691 bytes, `e4078b7a78aea389ffdfd27a30b77c3ddbb43fa0aa923db1253c01a49a559294`) plus `cudart-llama-b13465-bin-ubuntu-cuda-13.5-x64.tar.gz` (444,080,033 bytes, `f0cba6478bff51ac9cf5893e66d179ffbcbd3ffa8ac2334e7eeef8bb529bd49c`).
- `build_for(backend, platform_name=None)` selects the manifest by platform (`sys.platform` default); `installed_executable` defaults to `llama-server.exe` on Windows and `llama-server` elsewhere. `extract_runtime_archives` picks `zipfile` or `tarfile` by archive suffix, keeps `llama-server(.exe)`, `llama-cli(.exe)`, `*.dll` and `lib*.so*`, rejects traversal/absolute members, and sets `0755` on the extracted server and CLI binaries.
- `supervisor.py` needs no Job Object on Linux: `process.terminate()` + wait/kill already runs in the non-Windows branches; build args stay identical. The Linux tar layout (`llama-b13465/<files>` at one level) matches the flat-name extraction.

### D5. Linux hardware detection: nvidia-smi, then `/sys/class/drm`

- `nvidia-smi` on PATH is already platform-neutral and returns NVIDIA VRAM and CUDA major; it runs first.
- On Linux without NVIDIA, `_linux_gpus(sysfs_root)` iterates `/sys/class/drm/card*/device/`: reads `vendor` (`0x10de`, `0x1002`, `0x8086`) and `mem_info_vram_total`; reports a GPU only when a positive VRAM size is readable, with vendor mapped from the ID and `source="sysfs"`. Cards without a readable VRAM attribute are skipped rather than guessed, so the result degrades to CPU. `total_ram_bytes` already uses `os.sysconf` off Windows.
- `detect_hardware` gains an optional `sysfs_root` parameter (default `/sys/class/drm`) so tests can inject fixtures on any platform.

### D6. Release automation in `gates.yml`

- Add a `linux-appimage` job on `ubuntu-latest` (`needs: [backend, frontend]`): Node 20, `uv sync --group dev`, `bash scripts/installer/build-appimage.sh`, smoke `APPIMAGE_EXTRACT_AND_RUN=1 ./...AppImage gpro --help` and `gpro db init --db ...`, upload `linux-appimage` artifact (AppImage + `.sha256`).
- Add a `release` job with `needs: [backend, frontend, acceptance, browser, windows-installer, linux-appimage]`, `if: startsWith(github.ref, 'refs/tags/v')`, `permissions: contents: write`: download both artifacts, verify `v$(pyproject version) == $GITHUB_REF_NAME`, build `SHA256SUMS` from the `.sha256` files, and run `gh release create "$GITHUB_REF_NAME" --verify-tag --generate-notes --title "Genealogy Pro $GITHUB_REF_NAME"` with the `.exe`, `.AppImage` and checksums.
- Tag push already runs the full gates workflow, so releases reuse the same gate jobs instead of duplicating them in a second workflow. Pushing `main` first lets the Linux build be verified before the tag is pushed.

### D7. Icon asset

- A committed 256×256 `scripts/installer/genealogy-pro.png` (generated once from a small Python script) is used for the AppImage root icon, `.DirIcon` and `usr/share/icons/hicolor/256x256/apps/genealogy-pro.png`. No icon exists in the repository today.

## Risks / Trade-offs

- AppImage built on `ubuntu-latest` (glibc of newest Ubuntu) may not run on older distros with older glibc → keep the payload to Python 3.12 + stdlib wheels and document the tested baseline; future mitigation is building in an older container.
- Browser-launched Linux app leaves the server running after the tab closes → print the URL on start, document stopping via SIGTERM/Ctrl-C, and keep the single-instance guard so a second launch does not start a second server.
- Linux `secrets.bin` is permission-protected, not encrypted → documented in README, app README and spec; DPAPI stays on Windows.
- `/sys/class/drm` VRAM attribute availability varies by driver (`amdgpu` exposes `mem_info_vram_total`; some drivers do not) → skip unknown cards, fall back to CPU, never guess.
- `ubuntu-latest` may lack FUSE for `appimagetool` → `APPIMAGE_EXTRACT_AND_RUN=1`.
- GitHub Release creation from CI needs `contents: write`; the workflow grants it only to the tag-gated release job.
- Tests that hardcode `llama-server.exe` or Windows archive names must become platform-aware so the Linux CI job stays green.

## Migration Plan

Additive: no schema migration, no change to deterministic behavior or CLI defaults. Deploy by pushing the implementation to `main`, letting CI prove the Linux AppImage and Windows installer builds, then tagging `v0.1.0` and pushing the tag to publish the release. Rollback removes the Linux manifest entries, browser window, credentials branch, packaging scripts and CI jobs; Windows behavior is unchanged and user data is untouched.
