# Spec Delta

## Purpose

Prints what the engine already concluded: a proof argument assembled from the stored chain, with the weights it used, the witnesses it quotes and the caveats it earns, and nothing it did not compute.

## ADDED Requirements

### Requirement: A report is built from the stored chain only

The system SHALL assemble a proof argument from the provenance chain it is given, MUST print the stored arithmetic and the weights that were applied, and MUST NOT compute a second verdict or a second score of its own.

#### Scenario: The claim row states the gate word, not a new number

- **WHEN** a proof argument is built for a proven claim
- **THEN** its claim row carries the verdict word and the stored arithmetic, with no number invented by the report

#### Scenario: A chain with no stored arithmetic says so

- **WHEN** the chain carries no stored component scores
- **THEN** the report states that instead of printing a plausible calculation

### Requirement: A report states what it cannot support

The system SHALL name the reason a conclusion failed the gate and MUST NOT present an unproven conclusion as established.

#### Scenario: A failed gate says where to look

- **WHEN** a conclusion did not pass the gate
- **THEN** the report names the failing condition

#### Scenario: A score without a band prints no band

- **WHEN** a stored score carries no band
- **THEN** the report prints the arithmetic without naming a band

### Requirement: Reports honour redaction

The system SHALL omit a living subject's quotations while keeping the documents cited when the report is built in redacted mode.

#### Scenario: A living subject loses the quotation and keeps the document

- **WHEN** a redacted proof argument is built for a living subject
- **THEN** the quoted text is withheld and the document reference remains

### Requirement: A report renders the same bytes twice

The system SHALL produce identical output for identical input, and MUST escape text for safe HTML rendering with print styling and no PDF library.

#### Scenario: Rendering twice yields the same report

- **WHEN** the same chain is rendered twice
- **THEN** the two reports are byte-identical

#### Scenario: The checked-in golden report still matches

- **WHEN** the argument fixture is rendered
- **THEN** the output equals the checked-in golden file
