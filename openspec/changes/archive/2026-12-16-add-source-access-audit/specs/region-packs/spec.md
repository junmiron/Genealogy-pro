# Spec Delta

## ADDED Requirements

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
