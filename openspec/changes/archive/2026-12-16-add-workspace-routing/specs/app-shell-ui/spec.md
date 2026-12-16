# Spec Delta

## ADDED Requirements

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
