# Spec Delta

## Purpose

Hosts the workspace: one loopback server that serves the API and the built browser app, where every screen reads the same answer the CLI prints and nothing in the browser decides anything.

## Requirements

### Requirement: One loopback server serves the API and the app

The system SHALL serve the HTTP API and the built frontend from a loopback address with a single command, MUST migrate the database at startup through the same idempotent path as initialization, and MUST answer the API alone when no frontend build exists.

#### Scenario: A fresh database is migrated at startup

- **WHEN** the server starts against a database created by an older schema
- **THEN** it applies the pending migrations before answering

#### Scenario: No build is a supported state

- **WHEN** the frontend has not been built
- **THEN** the API answers and the server says the app is unavailable

### Requirement: No route computes a verdict

The system SHALL answer every read by calling the same view module the CLI calls, MUST NOT place adjudication logic in a route or a frontend component, and MUST NOT accept the confidence band floor as a request parameter.

#### Scenario: The browser cannot lower the band floor

- **WHEN** a request supplies a band or threshold parameter
- **THEN** it has no effect on the answer

#### Scenario: Review decisions use one door

- **WHEN** a review decision is submitted
- **THEN** it goes through the queue route and the same refusal sentences the CLI prints

### Requirement: One connection per request survives concurrency

The system SHALL open one database connection per request, close it at the end, and MUST serve concurrent requests without errors on a connection created for a different worker thread.

#### Scenario: Concurrent requests do not fail

- **WHEN** several requests are served at the same time by real uvicorn
- **THEN** every one of them answers without a server error

### Requirement: Deterministic reads stay inside their budget

The system SHALL answer a person page, a timeline, a tree of up to five hundred nodes and a provenance chain at p95 under two hundred milliseconds.

#### Scenario: A 500-node page reads inside 200 ms

- **WHEN** the person page is read for a five-hundred-node tree
- **THEN** p95 latency stays under two hundred milliseconds

### Requirement: Every view is URL-addressable

The workspace SHALL expose each destination and section at its own route, and SHALL restore the same view on reload, back and forward.

#### Scenario: Reload keeps the view

- **WHEN** the user reloads a URL such as `#/investigacion/sources`
- **THEN** the same destination and section are shown

#### Scenario: Unknown route falls back

- **WHEN** the hash does not match a known route
- **THEN** the default destination `#/arbol/tree` renders

#### Scenario: Person deep link

- **WHEN** `#/person/PER-1` is opened
- **THEN** that person's page renders, and an unknown person id renders a not-found state inside the same route

#### Scenario: Back and forward

- **WHEN** the user navigates between two destinations and presses back
- **THEN** the previous destination is shown

### Requirement: Only the active section is mounted and fetching

The workspace SHALL mount only the section for the current route and MUST NOT fetch data for unmounted sections.

#### Scenario: Cold load of one destination

- **WHEN** the app loads at `#/decisiones/review`
- **THEN** only the review section's data requests are issued

#### Scenario: Leaving unmounts

- **WHEN** the user moves to another destination
- **THEN** the previous section is unmounted and stops fetching

### Requirement: One shared person context

The workspace SHALL keep one URL-backed person selection (id and label), one people directory and one AI status, all owned by a shell provider. Every view SHALL read that context instead of building its own picker or probing the model server on mount.

#### Scenario: One person control

- **WHEN** the shell renders
- **THEN** exactly one person-identification control exists

#### Scenario: Selecting a person updates every view

- **WHEN** a person is selected anywhere
- **THEN** the person page and the other views show that person without a second selector

#### Scenario: The directory is not the coverage report

- **WHEN** the people directory loads
- **THEN** it comes from the person search resource and recent persons, not from `GET /api/coverage`

#### Scenario: No mount-time AI probe

- **WHEN** a view mounts
- **THEN** it does not call the AI status endpoint with a forced refresh; a user-initiated refresh may still do so

### Requirement: Navigation never injects into the DOM

Navigation SHALL pass typed targets through the shell. A claim target MUST open the claim surface and MUST NOT be typed into a person search.

#### Scenario: A claim link opens the chain

- **WHEN** the user opens a claim from the tree
- **THEN** the chain view for that claim id is shown and no person search is submitted

### Requirement: Refresh is cache invalidation, not reload

A tree switch, import or review decision SHALL refresh affected data through the shared cache. The only remaining full reload is the error boundary's unrecoverable case.

#### Scenario: Tree switch keeps the view

- **WHEN** the active tree changes
- **THEN** affected reads refetch while the active route and form state are kept

#### Scenario: Error boundary

- **WHEN** a section throws
- **THEN** that destination shows the boundary, and its reload remains available

### Requirement: Dialogs are accessible

Modal UI SHALL use a dialog primitive with a modal role, a focus trap, Escape to close and focus restored to the trigger. Destructive confirmation MUST NOT use native `confirm` or `alert`.

#### Scenario: Keyboard dialog

- **WHEN** a dialog opens
- **THEN** focus moves inside it, Escape closes it, and focus returns to the trigger

#### Scenario: Destructive confirmation

- **WHEN** the user deletes a tree or a source
- **THEN** the confirmation is an in-app dialog

### Requirement: Failures are visible

Every request SHALL render an error state when it fails. A failure MUST NOT be silently discarded.

#### Scenario: A failed catalog read

- **WHEN** the catalog request fails
- **THEN** an error message is shown instead of an empty list

### Requirement: The interface is bilingual with centralized strings

The workspace SHALL render Spanish and English from one string catalog with a locale context and one glossary. No component SHALL hardcode user-facing text.

#### Scenario: Locale switch

- **WHEN** the locale is English
- **THEN** the shell and views render English strings from the catalog

#### Scenario: No hardcoded strings

- **WHEN** a component renders user-facing text
- **THEN** the text comes from the catalog key, checked by the test suite

### Requirement: Arrival records are accepted as a file or as pasted text

The system SHALL accept an arrival record type from an uploaded text or image file, or from pasted text with no file. It MUST keep the submitted content as media with its source, and MUST record that source so that migration analysis reads it.

#### Scenario: Pasted text with no file

- **WHEN** a user picks an arrival record type, a person, and pastes a results table
- **THEN** the text is stored as media and the matching row appears in the review queue

#### Scenario: The source is visible to migration analysis

- **WHEN** an arrival record is stored from the upload screen
- **THEN** its source type is one that migration analysis reads

#### Scenario: A file that cannot be read

- **WHEN** a PDF is uploaded as an arrival record with no pasted text
- **THEN** no proposal is queued and the response says the format cannot be read

### Requirement: The upload screen reports what was read and what was left out

The system SHALL return the rows read from an arrival record and the reason for each row not proposed, and the screen MUST show both. The browser MUST NOT choose which rows are proposed.

#### Scenario: No row matches

- **WHEN** no row of a table matches the selected person
- **THEN** the screen lists the rows and the reason, and reports zero proposals

#### Scenario: No person selected

- **WHEN** an arrival record is submitted with no person
- **THEN** the rows are reported and nothing is queued

### Requirement: Review shows why a suggestion is uncertain

The system SHALL include a proposal's match status and reason in the review queue response, and the review screen MUST show them when the status is uncertain.

#### Scenario: An uncertain arrival is labelled

- **WHEN** the reviewer opens a queue holding an uncertain arrival proposal
- **THEN** its card says it is uncertain and why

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
