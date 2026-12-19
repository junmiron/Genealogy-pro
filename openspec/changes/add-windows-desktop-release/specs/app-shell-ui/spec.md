# Spec Delta

## ADDED Requirements

### Requirement: A Windows installer installs the app per-machine

The Windows release SHALL ship an `.exe` installer that installs a self-contained application (no Python, Node or uv on the target machine) under `Program Files`, creates Start Menu and Desktop shortcuts and registers an uninstall entry. The installer and uninstaller MUST NOT store or modify user data, so reinstalling or upgrading keeps the user's library and settings.

#### Scenario: Fresh install on Windows 11

- **WHEN** the user runs the installer with elevation on a clean Windows 11 machine
- **THEN** the app is installed under `Program Files`, appears in Start Menu and Apps, and launches from the shortcut

#### Scenario: Upgrade keeps the library

- **WHEN** the user installs a newer version over an existing one
- **THEN** shortcuts and binaries are replaced and the user's database, models and settings are unchanged

#### Scenario: Uninstall keeps user data

- **WHEN** the user uninstalls the app
- **THEN** the program directory and shortcuts are removed and the per-user library and settings remain

### Requirement: The desktop window serves the app from loopback

The desktop entry point SHALL open a native Windows window (WebView2) pointed at the same single loopback server that serves the API and built frontend, MUST bind only to loopback, and MUST stop the server when the last window closes. A second launch MUST focus the existing window instead of starting another server.

#### Scenario: Launch opens the workspace

- **WHEN** the user starts the installed app
- **THEN** a native window opens showing the workspace from the loopback server

#### Scenario: Closing the window stops the server

- **WHEN** the user closes the window
- **THEN** the window closes and the server process exits, leaving no listening port

#### Scenario: Second launch reuses the instance

- **WHEN** the user starts the app while it is already open
- **THEN** the existing window is brought to the front and no second server is started

### Requirement: User data lives in writable per-user locations

The installed app SHALL keep settings, managed runtime, downloaded models and logs under the per-user local application data folder, and SHALL keep the database and exports in a user-visible documents folder by default, each overridable by the user. The app MUST NOT write user data under `Program Files`, and the development and CLI default paths MUST stay unchanged.

#### Scenario: First desktop launch creates per-user folders

- **WHEN** the installed app starts for the first time
- **THEN** its settings, model cache and log folders are created under the per-user local application data folder, not under `Program Files`

#### Scenario: The library folder is configurable

- **WHEN** the user sets a different library folder in Settings
- **THEN** the database is created or opened there and later launches use that folder

#### Scenario: CLI defaults are unchanged

- **WHEN** a developer runs `gpro` from a checkout without desktop settings
- **THEN** the database path and environment-variable overrides behave as before

### Requirement: First-run setup offers local, cloud or skip

On first launch with no saved AI choice, the app SHALL present a setup wizard offering Local AI (managed inference on this device), Cloud AI (an OpenAI-compatible provider) or Skip. The chosen mode SHALL be persisted, re-openable from Settings, and Skip MUST leave every deterministic workspace surface available.

#### Scenario: First launch shows the three choices

- **WHEN** the installed app starts with no saved choice
- **THEN** the setup wizard is shown before the workspace with Local AI, Cloud AI and Skip

#### Scenario: Setup is not shown again

- **WHEN** the user completes or skips the wizard and relaunches
- **THEN** the workspace opens directly without the wizard

#### Scenario: The wizard can be reopened

- **WHEN** the user opens AI setup from Settings
- **THEN** the wizard appears with the current choice selected and can be changed

#### Scenario: Skipping keeps deterministic features

- **WHEN** the user chooses Skip with no model server available
- **THEN** the workspace opens and every deterministic surface answers

### Requirement: Each setup mode states where data goes

The Local AI option SHALL state that after the model download, prompts, document text and images stay on this device. The Cloud AI option SHALL state that prompts, document text, images and derived text are sent to the configured provider. Neither notice MUST be hidden behind another click before the user commits to a mode.

#### Scenario: Local option shows the on-device notice

- **WHEN** the setup wizard is shown
- **THEN** the Local AI option includes the on-device statement and the model download size

#### Scenario: Cloud option shows the data-transfer notice

- **WHEN** the setup wizard is shown
- **THEN** the Cloud AI option states that content is sent to the provider the user configures

### Requirement: Cloud AI setup collects and protects provider settings

The Cloud AI form SHALL collect the provider base URL, model id and API key, SHALL require HTTPS except on loopback, SHALL mask the key after entry and MUST NOT display a saved key again. Saving MUST test reachability and show the provider's answer without echoing the key.

#### Scenario: Missing key is refused

- **WHEN** the user saves a cloud provider with no API key
- **THEN** the form reports that a key is required and stores nothing

#### Scenario: Remote plain HTTP is refused

- **WHEN** the user enters an `http://` base URL that is not loopback
- **THEN** the form rejects it and asks for an HTTPS URL

#### Scenario: Test reports reachability

- **WHEN** the user saves a reachable provider
- **THEN** the wizard reports that the provider answered and does not show the key

### Requirement: Setup and settings screens are bilingual and accessible

The setup wizard and the settings section it lives in SHALL render every label, notice and error from the same string catalog as the rest of the workspace, SHALL work by keyboard alone, and SHALL keep the dialog focus and Escape behavior of other dialogs.

#### Scenario: English and Spanish labels

- **WHEN** the locale is English and then Spanish
- **THEN** the wizard's labels and notices change language from the catalog with no hardcoded text

#### Scenario: Keyboard-only setup

- **WHEN** the user navigates the wizard with the keyboard only
- **THEN** every choice, field and button can be reached and activated with visible focus
