# Spec Delta

## Purpose

Makes a geography data rather than code: one validated YAML pack per region, bound to a database and read by the engine, so adding Poland is a file rather than a branch.

## Requirements

### Requirement: A region ships as data

The system SHALL describe a region through a declarative pack file declaring its languages, record types, naming conventions, name-variant rules, month vocabularies, place vocabulary and corridors, and MUST NOT require an engine change to add a region.

#### Scenario: A shipped pack loads without code changes

- **WHEN** a pack is added under the packs directory
- **THEN** the loader validates it and the engine reads its declared fields

### Requirement: A pack is a property of the database and is never inferred

The system SHALL bind at most one pack to a database, MUST validate a pack before it is bound, and MUST NOT guess a pack from a surname, provider or place string. With no pack bound, the shipped defaults MUST apply.

#### Scenario: An invalid pack can never be bound

- **WHEN** binding is attempted with a pack that fails validation
- **THEN** the binding is refused and the previous binding is unchanged

#### Scenario: Nothing is guessed from the data

- **WHEN** a database holds Galician records but no pack is bound
- **THEN** default vocabulary and rules apply rather than Galician ones

### Requirement: The loader refuses rather than repairs

The system SHALL reject a pack with an unknown field, an invalid record-year window, a rule id with no registered implementation, an authority id that is not a QID, or hypocorism groups that overlap or hold fewer than two members. All problems in a file MUST be reported in one message.

#### Scenario: A misspelled field is an error

- **WHEN** a pack declares a field the schema does not define
- **THEN** loading fails and the message lists the field and the schema's fields

#### Scenario: Overlapping hypocorism groups are refused

- **WHEN** a pack places one name in two hypocorism groups
- **THEN** loading fails instead of asserting a transitivity the engine does not apply

### Requirement: Folding is layered and the engine owns the order

The system SHALL apply case and accent folding universally, MUST apply region-specific letter trades and sound folding only when a pack names them, and MUST order rule phases in the engine so reordering a pack's list cannot change a score.

#### Scenario: Sound folding stays off until a pack asks for it

- **WHEN** no pack names the sound-folding rule
- **THEN** names that differ by that fold do not compare equal

#### Scenario: Reordering a pack's rules changes nothing

- **WHEN** the same set of name-variant rules is listed in a different order
- **THEN** the comparison score is identical

### Requirement: A pack cannot move a confidence number on its own

The system SHALL refuse a pack that tries to declare scoring weights, because a weight belongs to the versioned confidence policy and changing it alters conclusions retroactively.

#### Scenario: A weight override in a pack is refused

- **WHEN** a pack declares component weights
- **THEN** loading fails as an unknown field until an approved policy change adds the capability

### Requirement: A source records what was observed about its access

A pack source MAY declare an access profile holding the check date, link state, barrier, interface, page rendering, robots and terms stance, the terms address, and any permission or owner decision. The loader MUST reject unknown fields and unknown values, and MUST NOT accept a declared access method.

#### Scenario: A valid profile loads

- **WHEN** a pack source declares a complete profile using known values
- **THEN** the pack loads and the profile is available for that source

#### Scenario: A misspelled value is refused

- **WHEN** a profile states a barrier the schema does not define
- **THEN** loading fails and names the source, the field and the allowed values

#### Scenario: A pack cannot declare its own method

- **WHEN** a profile contains a field naming an access method
- **THEN** loading fails as an unknown field

#### Scenario: A source without a profile still loads

- **WHEN** a pack source declares no access profile
- **THEN** the pack loads and the source is treated as manual

### Requirement: An audited pack is complete

A pack that the project lists as audited MUST carry an access profile for every source it declares.

#### Scenario: A new source cannot slip in unchecked

- **WHEN** a source without a profile is added to an audited pack
- **THEN** the project checks fail and name that source
