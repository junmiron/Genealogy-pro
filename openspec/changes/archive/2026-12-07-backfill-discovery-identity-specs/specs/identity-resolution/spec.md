# Spec Delta

## Purpose

Proposes that two records may be the same person, scores the proposal from named signals, and leaves the decision — and the identity itself — to a human.

## ADDED Requirements

### Requirement: The identity score uses the fixed signal weights

The system SHALL score an identity suggestion from the normative signals (parents, name, birth year, birth place, spouse, residence) using their fixed weights, MUST normalize the total to a zero-to-hundred score, and MUST count a missing signal as zero rather than as agreement. An unknown signal or a value outside its range MUST be refused.

#### Scenario: A missing signal cannot invent a match

- **WHEN** a suggestion carries only a matching name
- **THEN** the score reflects the name weight alone and the absent signals contribute nothing

#### Scenario: An out-of-range signal is refused

- **WHEN** a signal value falls outside zero to one
- **THEN** scoring fails instead of clamping silently

### Requirement: Scores map onto the normative bands

The system SHALL classify a score of ninety or above as a merge candidate, seventy to eighty-nine as manual review, and below seventy as rejected.

#### Scenario: The band follows the score

- **WHEN** a suggestion scores ninety
- **THEN** it is a merge candidate; a score of eighty-nine is manual review

### Requirement: A candidate is source-backed and queued for a human

The system SHALL enqueue a candidate only with the source-backed reference that supports it, MUST decide only pending candidates, and MUST record confirm or reject with provenance. Confirming a match MUST record the decision without mutating or merging person rows, and an auto-merge MUST NOT exist at any score.

#### Scenario: A below-threshold suggestion is refused

- **WHEN** a candidate below the threshold is submitted
- **THEN** it is refused rather than queued

#### Scenario: Confirming records a decision and changes no person

- **WHEN** a pending candidate is confirmed
- **THEN** the decision is audited and no person row is merged or deleted

#### Scenario: A decided candidate cannot be decided again

- **WHEN** a decision is submitted for a candidate that is no longer pending
- **THEN** the decision is refused
