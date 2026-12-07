# Spec Delta

## Purpose

Reads a handwritten or printed page with a local vision model and turns the reading into suggestions a human decides on, never into conclusions the model wrote.

## ADDED Requirements

### Requirement: Transcription carries per-segment confidence and a review band

The system SHALL return transcribed text with a confidence for each segment and MUST classify the result for review: trusted at ninety-five or above, review recommended from eighty to ninety-four, manual review required from seventy to seventy-nine, and uncertain below seventy. No band MAY be auto-accepted.

#### Scenario: A low-confidence reading is never accepted on its own

- **WHEN** a transcription scores below seventy
- **THEN** it is marked uncertain and waits for a human

#### Scenario: A trusted reading is still a proposal

- **WHEN** a transcription scores ninety-five or above
- **THEN** it is marked trusted and still enters the review queue

### Requirement: Extraction produces proposals, not conclusions

The system SHALL turn an extracted record into proposed evidence carrying the model id, prompt hash, raw response and timestamp, and MUST NOT write a claim, a status or a person from model output.

#### Scenario: A validated extraction lands only in the queue

- **WHEN** an extraction passes validation
- **THEN** its rows appear in the review queue and nothing appears in the conclusion tables

#### Scenario: A proposal keeps the page and prompt it came from

- **WHEN** a proposal is stored
- **THEN** it names the source page and the prompt that produced it

### Requirement: The review queue is the only door and every decision is audited

The system SHALL decide only pending proposals, MUST require a reason to reject, MUST record an optional human correction without discarding the model's words, and MUST write the decision with provenance naming the model that suggested and the human who decided. A decided proposal MUST leave the pending queue but stay readable.

#### Scenario: A model cannot withdraw its own suggestion

- **WHEN** the AI layer attempts to decide or remove a proposal
- **THEN** the attempt fails

#### Scenario: Rejecting at second glance

- **WHEN** a proposal has already been decided and a second decision is attempted
- **THEN** the second decision is refused

#### Scenario: Accepting reaches the scored tree

- **WHEN** a pending proposal is accepted
- **THEN** evidence citing the source and a hypothesis claim are written, and the tree read path shows them

### Requirement: Lineage suggestions are queued but never accepted as facts

The system SHALL queue a suggested parent or spouse relationship and MUST refuse to accept it as an established conclusion, because a relationship needs evidence the model did not supply.

#### Scenario: A lineage suggestion cannot be accepted as a fact

- **WHEN** a queued lineage suggestion is accepted
- **THEN** the acceptance is refused rather than writing a proven relationship

### Requirement: Transcription time is pinned to recorded bytes

The system SHALL hold one 300 dpi page to sixty seconds at p95, with a hard three-hundred-second cap and cancellation, and MUST check the timing against recorded fixture bytes rather than a claim.

#### Scenario: A recorded page proves the budget is reachable

- **WHEN** the recorded fixture is replayed
- **THEN** its measured round-trip stays inside the target and exceeding it fails the check
