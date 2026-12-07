# Spec Delta

## Purpose

Turns a file the researcher already has — a photo, a scan, a saved page — into evidence with a citation, through a managed media store that never stores the same bytes twice.

## ADDED Requirements

### Requirement: Captured files live in a managed store addressed by content

The system SHALL copy a captured local file into the managed media store and record its content hash, MIME type and size. Two files with identical bytes MUST resolve to one media object whatever their names, and a capture MUST NOT overwrite an existing object's hash.

#### Scenario: The same bytes are one object

- **WHEN** two files with identical content are captured under different names
- **THEN** one media object holds them and the second capture reports a duplicate

#### Scenario: A guessed MIME type says so

- **WHEN** the file's suffix does not identify its type
- **THEN** the stored type is reported as a guess rather than presented as certain

### Requirement: Capture produces evidence with its source

The system SHALL let a captured file become an evidence record citing a source, and MUST reuse the source row when the same document is cited again. A capture MUST NOT create a person.

#### Scenario: A typed fact becomes source, extract and conclusion

- **WHEN** a fact is entered by hand with its citation
- **THEN** a source, an extract and a claim are written through the guarded repositories

#### Scenario: An unknown person writes nothing

- **WHEN** a capture names a person that does not exist
- **THEN** the capture fails and no partial records are left behind

### Requirement: A capture failure never leaves half a record

The system SHALL surface a capture failure as an error and MUST NOT leave a media row, an evidence row or a link behind when the capture did not complete. A connection with an open transaction the capture does not own MUST be refused.

#### Scenario: A refused capture leaves nothing

- **WHEN** a capture fails part-way
- **THEN** no media, evidence or link row remains
