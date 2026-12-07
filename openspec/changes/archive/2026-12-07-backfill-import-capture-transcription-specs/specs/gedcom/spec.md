# Spec Delta

## Purpose

Carries research in and out of the system without damaging it: lossless GEDCOM 5.5.1 parsing and writing, identity anchored on producer ids so a re-import updates instead of duplicating, and a repair report for everything the file gets wrong.

## ADDED Requirements

### Requirement: GEDCOM round-trips without losing what the vendor wrote

The system SHALL parse and serialize GEDCOM 5.5.1 while preserving unknown and vendor-specific tags verbatim, and MUST keep encoding details intact: a UTF-8 BOM is stripped on read and reproduced on write, and CRLF line endings are preserved. Importing the export of an imported file MUST yield the same model.

#### Scenario: An unknown vendor tag survives the round trip

- **WHEN** a file carrying a tag the parser does not model is imported and exported
- **THEN** the tag is written back with its original value and level

#### Scenario: Import, export, import yields the same model

- **WHEN** an imported file is exported and the export is imported again
- **THEN** the resulting model is identical to the first import

### Requirement: Re-import is idempotent and identity is anchored on producer ids

The system SHALL record producer-side identities as external references (provider, tag, value) and resolve an incoming record by them before considering a new person. Re-importing an unchanged export MUST write nothing, and re-importing an updated export MUST update the person in place rather than minting a duplicate.

#### Scenario: Re-importing the same file writes nothing

- **WHEN** an already-imported file is imported again
- **THEN** no row is written and the report says so

#### Scenario: A changed export updates in place

- **WHEN** a re-import carries a changed name for a person identified by the same external reference
- **THEN** the existing person is updated and no second person is created

### Requirement: Married names stay first-class and searchable

The system SHALL store a married name from a vendor tag as an alternate surname with a name-variant edge, so the person is found under both the paternal and the married surname.

#### Scenario: A married surname is searchable beside the birth surname

- **WHEN** an imported record states a married name
- **THEN** searching either surname returns the same person

### Requirement: Inline sources and citation quality are preserved

The system SHALL turn an inline source text without a pointer into a real source record rather than discarding it, and MUST keep a stated citation quality on the evidence-to-claim support it qualifies. A repeated citation of the same document MUST reuse the row instead of duplicating it.

#### Scenario: An inline source becomes a real source

- **WHEN** a record cites a document inline with no pointer
- **THEN** a source row is created and cited by the evidence

#### Scenario: A repeated citation does not duplicate support

- **WHEN** two records cite the same document
- **THEN** one source and one extract serve both

### Requirement: Import reports what it repaired and what it dropped

The system SHALL report unknown tags, skipped records and repairs explicitly, MUST exit non-zero when a record was skipped, and MUST NOT silently discard a record it could not map.

#### Scenario: A skipped record is named and the exit code fails

- **WHEN** a record cannot be mapped during import
- **THEN** the report names it, the records that could be written are kept, and the command exits non-zero

### Requirement: Import writes through the guarded repositories

The system SHALL write imported records through the same guarded repositories as every other caller, and MUST leave the database untouched on a dry run or on an abort. An undecodable or empty file MUST abort before any write.

#### Scenario: A dry run writes nothing

- **WHEN** import runs with the dry-run flag
- **THEN** the report is printed and no row changes

#### Scenario: An abort rolls back earlier writes

- **WHEN** an import fails part-way through a file
- **THEN** the writes already made in that file are rolled back

### Requirement: A large import finishes inside its budget

The system SHALL import a 30,000-record file in under sixty seconds and MUST report progress while doing it.

#### Scenario: The 30k import stays inside its minute

- **WHEN** a 30,000-record corpus is imported
- **THEN** the run completes within sixty seconds and reports progress
