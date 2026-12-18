# Spec Delta

## ADDED Requirements

### Requirement: A refused extraction is retried once with the refusal as feedback

When an extraction answer is refused because a value is absent from its citation package, the system SHALL retry the extraction once, telling the model which values were refused and that every value must be one contiguous span copied verbatim from the transcript. The retry MUST NOT weaken the check: a value absent from the package MUST still be refused, and a second refusal MUST be reported as a refusal with nothing queued.

#### Scenario: The retry corrects the answer

- **WHEN** the first extraction names a person the package does not contain and the retry quotes only contiguous spans
- **THEN** the retry's record is accepted

#### Scenario: A second refusal still refuses the page

- **WHEN** the retry also names a value the package does not contain
- **THEN** the page is refused and nothing is queued
