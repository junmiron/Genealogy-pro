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
