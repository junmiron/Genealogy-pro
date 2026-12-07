# bulk-document-intake Specification

## Purpose

Lets users import a folder of JPG/PNG documents, extract evidenced birth/death/marriage facts locally, and review proposals for existing people before any tree change.

## Requirements

### Requirement: Bulk folder import is local and workspace-scoped

The system SHALL let a user start a bulk import from a local folder in the active workspace web panel. The system MUST process supported JPG/PNG files recursively, store raw files and OCR text locally, and MUST NOT send document or person data to third-party AI/OCR services.

#### Scenario: Start a JPG/PNG folder import

- **WHEN** the user selects a local folder and starts bulk import in web panel
- **THEN** the system records a batch run in the workspace DB and processes supported JPG/PNG files

#### Scenario: Unsupported file in folder

- **WHEN** a scanned folder contains an unsupported file
- **THEN** the system records that file as skipped with a reason and continues the run

### Requirement: Mode A creates proposals for a selected existing person

The system SHALL support a selected-person mode that targets one existing person. The system MUST create fact proposals only for that selected person and MUST NOT write tree changes before review approval.

#### Scenario: Mode A import

- **WHEN** the user runs bulk import in Mode A for an existing person
- **THEN** extracted evidenced facts create review proposals for that selected person only

### Requirement: Mode B matches only existing people with strict rules

The system SHALL support an existing-people matching mode with no new person creation. A confident match MUST require normalized full name match and birth year match within ±1 year. An ambiguous match MUST require top 2 existing people to match normalized full name and one corroborator (place or date) with no decisive difference. All other cases MUST be treated as no match.

#### Scenario: Confident match

- **WHEN** Mode B finds one existing person with normalized full name match and birth year within ±1 year
- **THEN** the system creates a proposal targeted to that existing person

#### Scenario: Ambiguous match

- **WHEN** Mode B finds top 2 existing people that both match normalized full name and one corroborator (place or date) with no decisive difference
- **THEN** the system creates two uncertain proposals linked to the same ambiguity group

#### Scenario: No match

- **WHEN** Mode B cannot make a confident or ambiguous match
- **THEN** the system records the item as unmatched in the batch report and does not create a person-targeted proposal

### Requirement: Uncertain siblings resolve safely

The system MUST keep uncertain sibling proposals linked. When one uncertain sibling proposal is accepted, the system MUST auto-reject other pending siblings in the same group with an audit reason.

#### Scenario: Accept one uncertain sibling

- **WHEN** a reviewer accepts one proposal in an ambiguity group
- **THEN** the other pending sibling proposals in that group are auto-rejected with an audit reason

### Requirement: Bulk import is evidence-first and idempotent

The system SHALL keep raw files, OCR/transcription text, model/prompt metadata, and match reasons as evidence. The system MUST use DB as manifest source of truth, provide an exportable run report with view-details action, and MUST avoid duplicate imports by file hash plus mode plus target person.

#### Scenario: Rerun same import

- **WHEN** the user reruns the same folder with the same mode and target person
- **THEN** previously imported items are skipped as duplicates and no duplicate proposals are created

#### Scenario: Extraction scope

- **WHEN** OCR/text contains evidenced birth, death, or marriage date or year facts
- **THEN** the system creates fact proposals for those dates/years with supporting evidence and no hardcoded confidence
