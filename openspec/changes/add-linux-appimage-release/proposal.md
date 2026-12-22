# Proposal

## Why

The Windows desktop release exists, and the CI job builds an installer, but there is no published release at all: no tag, no GitHub Release, and no Linux artifact. A Linux researcher cannot install the app without a development checkout, and on Linux the desktop shell fails because it depends on Windows WebView2, cloud API keys cannot be stored (DPAPI is Windows-only), and the managed llama.cpp runtime manifest only lists Windows archives. A single `v0.1.0` release should ship a Windows `.exe` installer and a Linux `.AppImage` built from the same tagged commit.

## What Changes

- **Linux AppImage**: a self-contained x86_64 AppImage built on Ubuntu CI with PyInstaller and appimagetool, containing the `gpro` CLI, the desktop entry point, the built SPA and pinned data files. Launching it starts the loopback workspace server and opens the system default browser; `./GenealogyPro-<version>-x86_64.AppImage gpro ...` runs the bundled CLI. No Python, Node or uv is needed on the target machine, and nothing is written under the AppImage mount.
- **Linux desktop window**: the desktop entry point opens a native WebView2 window only on Windows; on Linux it opens the default browser and stays alive until interrupted (SIGINT/SIGTERM), while reusing the POSIX single-instance guard so a second launch reopens the existing workspace.
- **Linux cloud credentials**: on Windows the cloud API key stays DPAPI-encrypted; on non-Windows the key is written atomically to the per-user `secrets.bin` with mode `0600`, so Cloud AI can be configured on Linux. It is never written to settings, the database or logs, and the documentation states plainly that on Linux protection is filesystem permissions rather than encryption.
- **Linux managed local AI**: the pinned llama.cpp release `b13465` gains pinned Linux `tar.gz` archives (CUDA 13.5, Vulkan, CPU) with SHA-256 and sizes; archive extraction keeps `llama-server`, `llama-cli` and `lib*.so*` and marks the executables; the installed executable lookup is platform-aware; Linux hardware detection reads `nvidia-smi` on PATH and `/sys/class/drm` VRAM attributes for AMD/Intel cards, with RAM from `sysconf`.
- **Release automation**: a `linux-appimage` CI job builds the AppImage and its `.sha256` on every push next to the existing `windows-installer` job; a `release` job runs only on `v*` tags after all gates and both builds pass, checks the tag matches the `pyproject.toml` version, and publishes a GitHub Release with the Windows installer, the Linux AppImage and SHA-256 checksums.
- **Version `v0.1.0`**: the first tag and public GitHub Release for the current `0.1.0` version.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `app-shell-ui`: adds the Linux AppImage release artifact, the Linux browser-launched desktop behavior and the rule that a version tag publishes both release artifacts.
- `model-bridge`: extends cloud credential protection to Linux, hardware detection to Linux, and the pinned managed runtime manifest to Linux builds.

## Impact

- **New files**: `scripts/installer/genealogy-pro-linux.spec`, `scripts/installer/build-appimage.sh`, `scripts/installer/genealogy-pro.desktop`, `scripts/installer/genealogy-pro.png`.
- **Modified code**: `src/genealogy_pro/app/desktop.py` (browser window fallback), `src/genealogy_pro/app/credentials.py` (Linux user-only file), `src/genealogy_pro/app/settings.py` (0600 write), `src/genealogy_pro/ai/local_runtime/runtime.py` (Linux manifest, tar.gz extraction, platform-aware executable), `src/genealogy_pro/ai/local_runtime/hardware.py` (Linux sysfs detection).
- **CI**: `.github/workflows/gates.yml` gains `linux-appimage` and tag-gated `release` jobs; the existing `windows-installer` job's artifacts feed the release.
- **Docs**: `README.md`, `CHANGELOG.md` and `src/genealogy_pro/app/README.md` / `src/genealogy_pro/ai/README.md` describe Linux install, data locations and the Linux credential-protection caveat.
- **Dependencies**: none new (stdlib tarfile, webbrowser, os.chmod; PyInstaller and appimagetool are build tools).
- **No database schema change, no migration, no change to deterministic scoring or CLI defaults.**
