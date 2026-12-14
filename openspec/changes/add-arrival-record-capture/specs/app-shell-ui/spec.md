# Spec Delta

## ADDED Requirements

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
