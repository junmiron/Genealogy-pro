# Spec Delta

## ADDED Requirements

### Requirement: A Linux AppImage runs the workspace without installation

The Linux release SHALL ship a self-contained x86_64 AppImage containing the `gpro` CLI, the desktop entry point, the built SPA and the pinned data files, so no Python, Node or uv is needed on the target machine. Launching it SHALL start the existing loopback server and open the workspace in the system default browser; the AppImage MUST NOT write user data under its mount point and MUST keep per-user settings and the library under the same per-user locations as the desktop app.

#### Scenario: Launching the AppImage opens the workspace in a browser

- **WHEN** the user runs the AppImage on Linux with no arguments
- **THEN** the loopback server starts and the workspace URL opens in the system default browser

#### Scenario: The bundled CLI works through the AppImage

- **WHEN** the user runs `./GenealogyPro-<version>-x86_64.AppImage gpro db init --db <path>`
- **THEN** the bundled CLI runs and creates the database at that path

#### Scenario: Linux user data stays in per-user folders

- **WHEN** the AppImage launches on a clean Linux account
- **THEN** settings, logs, models and runtime live under `~/.local/share/GenealogyPro` and the library defaults to `~/Documents/Genealogy Pro`

### Requirement: A version tag publishes both release artifacts

The release workflow SHALL run after the Python and frontend gates succeed and SHALL publish a GitHub Release for a `v<version>` tag with the Windows installer, the Linux AppImage and their SHA-256 checksums. A tag whose version does not match the project version MUST fail before publishing, and the release artifacts MUST be built from the tagged commit.

#### Scenario: Tagged release publishes both artifacts

- **WHEN** a tag `v<version>` matching the project version is pushed
- **THEN** the release contains `GenealogyPro-Setup-<version>-x64.exe`, `GenealogyPro-<version>-x86_64.AppImage` and their `.sha256` files

#### Scenario: Mismatched tag fails

- **WHEN** a `v*` tag does not match the version in `pyproject.toml`
- **THEN** the release job fails and publishes nothing

## MODIFIED Requirements

### Requirement: The desktop window serves the app from loopback

The desktop entry point SHALL open a native Windows window (WebView2) on Windows pointed at the same single loopback server that serves the API and built frontend, and on Linux SHALL open the same loopback URL in the system default browser. It MUST bind only to loopback, MUST stop the server when the last window closes on Windows or when the Linux process is terminated, and a second launch MUST focus or reopen the existing instance instead of starting another server.

#### Scenario: Launch opens the workspace

- **WHEN** the user starts the installed app
- **THEN** a native window opens showing the workspace from the loopback server

#### Scenario: Launch on Linux opens the browser

- **WHEN** the user starts the Linux desktop entry
- **THEN** the workspace URL opens in the default browser from the loopback server

#### Scenario: Closing the window stops the server

- **WHEN** the user closes the window on Windows, or terminates the Linux process
- **THEN** the window or process exits and the server leaves no listening port

#### Scenario: Second launch reuses the instance

- **WHEN** the user starts the app while it is already open
- **THEN** the existing window is brought to the front or the browser URL is opened again and no second server is started

### Requirement: User data lives in writable per-user locations

The installed app SHALL keep settings, managed runtime, downloaded models and logs under the per-user local application data folder, and SHALL keep the database and exports in a user-visible documents folder by default, each overridable by the user. The app MUST NOT write user data under `Program Files` on Windows or under the AppImage mount on Linux, and the development and CLI default paths MUST stay unchanged.

#### Scenario: First desktop launch creates per-user folders

- **WHEN** the installed app starts for the first time
- **THEN** its settings, model cache and log folders are created under the per-user local application data folder, not under `Program Files`

#### Scenario: The library folder is configurable

- **WHEN** the user sets a different library folder in Settings
- **THEN** the database is created or opened there and later launches use that folder

#### Scenario: CLI defaults are unchanged

- **WHEN** a developer runs `gpro` from a checkout without desktop settings
- **THEN** the database path and environment-variable overrides behave as before
