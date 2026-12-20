# Spec Delta

## MODIFIED Requirements

### Requirement: One shared person context

The workspace SHALL keep one URL-backed person selection (id and label), one people directory loaded from the person directory resource and recent persons, and one AI status, all owned by a shell provider. Every view SHALL read that context and SHALL show the selected person's label rather than a raw id. Selecting a person in the tree, focus selector or search SHALL update every view.

#### Scenario: One person control

- **WHEN** the shell renders
- **THEN** exactly one person-identification control exists

#### Scenario: Selecting a person updates every view

- **WHEN** a person is selected in the tree, search or focus selector
- **THEN** the person page, timeline, world map, deep research and document ingest views show that person's label without a second selector

#### Scenario: Initial selection

- **WHEN** the workspace opens on a section route with no selected person and the directory is not empty
- **THEN** the shell selects the first directory person so research views are usable immediately

#### Scenario: The directory is not the coverage report

- **WHEN** the people directory loads
- **THEN** it comes from `GET /api/persons` and recent persons, not from `GET /api/coverage`

#### Scenario: Failed directory read

- **WHEN** the people directory request fails
- **THEN** the shell shows the error and does not present an empty directory as a complete tree

#### Scenario: No mount-time AI probe

- **WHEN** a view mounts
- **THEN** it does not call the AI status endpoint with a forced refresh; a user-initiated refresh may still do so

### Requirement: The interface is bilingual with centralized strings

The workspace SHALL render Spanish and English from one string catalog with a locale context and one glossary. Shell navigation, header, tree studio and person inspector MUST NOT hardcode user-facing text, and MUST NOT use decorative emoji as navigation or action labels.

#### Scenario: Locale switch

- **WHEN** the locale is English
- **THEN** the shell and views render English strings from the catalog, and the document language follows the selected locale

#### Scenario: No hardcoded strings

- **WHEN** a component renders user-facing text
- **THEN** the text comes from the catalog key, checked by the test suite

#### Scenario: Legacy evidence panels are bilingual

- **WHEN** the locale is Spanish or English
- **THEN** chain, conflicts, coverage, review, tree/timeline, living, AI status, deep research, GEDCOM, document ingest, consistency, custom sources, person page and queue panels render their chrome from the catalog while server-provided prose remains verbatim

#### Scenario: Format helpers accept a locale

- **WHEN** a format helper is called from a component
- **THEN** it renders its wording in the active locale; direct callers that pass no locale keep the English default

### Requirement: Dialogs are accessible

Modal UI SHALL use a dialog primitive with a modal role, a focus trap, Escape to close and focus restored to the trigger. Destructive confirmation MUST NOT use native `confirm` or `alert`. Forms opened from the tree studio SHALL use the same dialog primitive.

#### Scenario: Keyboard dialog

- **WHEN** a dialog opens
- **THEN** focus moves inside it, Escape closes it, and focus returns to the trigger

#### Scenario: Destructive confirmation

- **WHEN** the user deletes a tree or a source
- **THEN** the confirmation is an in-app dialog

## ADDED Requirements

### Requirement: Live people directory endpoint

The system SHALL expose `GET /api/persons` returning live persons with id and display label, SHALL support case-insensitive filtering by label or id, SHALL bound the result with a limit, and MUST NOT return retired persons.

#### Scenario: Directory lists live people

- **WHEN** a client requests `/api/persons`
- **THEN** every live person is returned with its id and display label, ordered deterministically

#### Scenario: Retired people are excluded

- **WHEN** a person has been tombstoned
- **THEN** that person does not appear in `/api/persons`

#### Scenario: Filtering and limit

- **WHEN** a client supplies `q` and `limit`
- **THEN** only matching live people are returned and no more than `limit` entries are sent

### Requirement: Tree studio is readable and navigable

The tree studio SHALL render generations as vertical rows with deterministic non-overlapping placement, SHALL draw parent-child lines by generation, SHALL show a legend for confidence bands, dashed gaps and witness counts, and SHALL fit the tree to the viewport on load. It SHALL support pan, zoom, fit, person selection by mouse and keyboard, and opening a witness line's provenance chain. Tree authoring actions SHALL be available from one place without hover-only card clutter.

#### Scenario: Tree fits and selects the focal person

- **WHEN** a tree loads for a person
- **THEN** all drawn nodes are inside the viewport and the focal person is marked selected

#### Scenario: Parent and child lines are readable

- **WHEN** links are drawn
- **THEN** ancestors appear above descendants, dashed links are visibly distinct, and each link's witness count is available as a labelled control that opens its chain

#### Scenario: Keyboard tree interaction

- **WHEN** the user focuses a person card and presses Enter or Space
- **THEN** that person is selected and the details inspector shows that person

### Requirement: Person inspector supports research next steps

The tree studio's person inspector SHALL show identity, lifespan, living status, family relationships and caveats, SHALL let the researcher add relatives and unlink or delete them through confirmed actions, SHALL edit the person's core fields, and SHALL provide shortcuts to the person's timeline, world map, deep research, document ingest, full person page and printable report.

#### Scenario: Open the selected person's research views

- **WHEN** the researcher chooses a research shortcut in the inspector
- **THEN** the shell navigates to that section with the same person selected

#### Scenario: Living status is explicit

- **WHEN** the person page read returns a living status
- **THEN** the inspector shows the status and who decided it rather than guessing from the death year

### Requirement: Coverage dashboard offers workflow next steps

The coverage dashboard SHALL present a research workflow guide with links to review decisions, document ingest, coherence checking and the selected person's research views, while keeping the coverage report itself free of buttons and percentages.

#### Scenario: Dashboard loads coverage

- **WHEN** the coverage report is read
- **THEN** the dashboard offers workflow links including review, ingest, coherence and tree navigation

#### Scenario: Coverage panel stays decision-free

- **WHEN** the coverage panel is rendered
- **THEN** it contains no button, input or percentage
