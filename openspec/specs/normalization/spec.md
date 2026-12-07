# normalization Specification

## Purpose

Turns the raw strings genealogists work with into comparable values: personal names, genealogical dates and place strings, with every uncertainty preserved rather than smoothed away.

## Requirements

### Requirement: Name parsing keeps the written form

The system SHALL parse a personal name into structured forms (given, surnames in declared order, suffixes, particles) while retaining the raw string exactly as written.

#### Scenario: A two-surname name is split in declared order

- **WHEN** a Galician name with paternal and maternal surnames is parsed
- **THEN** the surname parts are separated in the pack's declared order and the raw string is unchanged

### Requirement: Name comparison is rule-based and explained

The system SHALL compare names using token equivalence, phonetic similarity and registered variant rules, and MUST return a structured comparison carrying scores and the rules that fired. Case and accent folding is universal; region-specific letter trades apply only when a pack names them.

#### Scenario: Spelling variants compare equal

- **WHEN** two spellings differ only by a registered regional letter trade
- **THEN** the comparison reports equivalence and names the rule that matched

#### Scenario: An unknown rule id is refused

- **WHEN** a pack names a variant rule with no registered implementation
- **THEN** pack validation fails instead of silently skipping the rule

### Requirement: Genealogical dates parse and round-trip

The system SHALL parse the genealogical date grammar (exact, about, before, after, between, from/to, interpreted and dual-dated forms) against a configurable month vocabulary and calendar, and MUST format a parsed date back into a supported form.

#### Scenario: An interpreted date keeps its qualifier

- **WHEN** a date marked as interpreted or dual-dated is parsed and formatted
- **THEN** the qualifier and calendar marker survive the round trip

### Requirement: Place strings parse into dated components

The system SHALL split a place string into components and levels most-specific-first, MUST NOT rewrite the raw string, and MUST report resolution as matched, unmatched or ambiguous with every candidate kept.

#### Scenario: An ambiguous place keeps both candidates

- **WHEN** a parsed place matches more than one catalog entry
- **THEN** the resolver returns an ambiguous result carrying both candidates

#### Scenario: Whitespace is collapsed without changing words

- **WHEN** a place string contains repeated inner whitespace
- **THEN** the parsed components collapse the whitespace and keep every word intact
