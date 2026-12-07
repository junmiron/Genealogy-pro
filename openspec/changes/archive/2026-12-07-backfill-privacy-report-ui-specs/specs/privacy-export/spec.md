# Spec Delta

## Purpose

Keeps a living person's details out of anything that leaves the workspace, while still answering a subject access request in full and keeping the audit trail an erasure must not destroy.

## ADDED Requirements

### Requirement: Living status is a tri-state judgement with a reason

The system SHALL decide living status as yes, no or unknown, and MUST attach the reason and the actor to every judgement. A stored override MUST win over the rule, a death record MUST decide before any inference from birth, a person born inside the hundred-year window with no death record MUST be living, and unknown MUST stay unknown instead of being guessed either way.

#### Scenario: A stored answer is never overruled by the rule

- **WHEN** a person is stored as living and also has a death record
- **THEN** the stored answer stands

#### Scenario: Silence about a person is unknown, not dead

- **WHEN** a person has no birth year and no death record
- **THEN** the judgement is unknown with a reason, and the record is written in full

### Requirement: Redaction withholds the configured fields and says so

The system SHALL redact a living person's event dates and married surnames, including the marriages that would reveal them through a relative, MUST leave the name and the key intact, and MUST report which fields were withheld and how the full record can be printed. A person no judgement covers MUST be left untouched.

#### Scenario: A living person keeps a name and loses the dates

- **WHEN** a living person is redacted
- **THEN** the name and id survive, every date is withheld, and the note names the withheld fields

#### Scenario: A marriage does not leak the living spouse

- **WHEN** a living person's marriage is redacted
- **THEN** the marriage is stripped from the family record too

### Requirement: Export is redacted by default

The system SHALL redact living people on every export surface by default, and MUST require an explicit flag to include them, that flag's output naming the rule it bent. Redaction MUST be driven by the stored judgement rather than by any caller's state.

#### Scenario: A GEDCOM export omits living details

- **WHEN** a database containing a living person is exported without the include flag
- **THEN** the living person's dates and married names are absent from the file

### Requirement: Subject access answers with the stored rows and the trail

The system SHALL produce a subject access dossier holding every live and retired row about one person plus the audit trail, copying stored values rather than summarising or scoring them.

#### Scenario: A dossier carries retired rows too

- **WHEN** a dossier is built for a person with retired records
- **THEN** the retired rows and their audit entries are included

### Requirement: Erasure is retirement, never deletion

The system SHALL satisfy an erasure by tombstoning the rows and appending the reason to the provenance log, and MUST NOT remove history. A retirement of a person who still has live claims MUST be refused.

#### Scenario: Retiring keeps the row and the reason

- **WHEN** a person is retired
- **THEN** the row remains readable in history with who retired it and why

#### Scenario: A person with live claims cannot be retired

- **WHEN** retirement is attempted for a person whose claims are still live
- **THEN** the retirement is refused
