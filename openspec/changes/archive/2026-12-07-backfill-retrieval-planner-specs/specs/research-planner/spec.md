# Spec Delta

## Purpose

Turns a research question into the same deterministic plan every time, keeps that plan on disk so a session can be resumed, and measures it against the evidence the corpus actually returns.

## ADDED Requirements

### Requirement: A question always yields the same plan

The system SHALL build a plan containing source retrieval, extract retrieval, one hypothesis task per meaningful keyword, a date-filtered task when the question states a date, and a closing proof-argument task. The same question MUST map to the same session identity and the same task list in the same order, and question and function words MUST NOT become keywords.

#### Scenario: Regenerating the plan changes nothing

- **WHEN** the same question is planned twice
- **THEN** the two plans are identical, task for task

#### Scenario: A date adds a date-filtered task

- **WHEN** the question contains a year
- **THEN** the plan includes a date-filtered retrieval task

### Requirement: Sessions are resumable and never half-written

The system SHALL persist a plan beside the target database, MUST write it atomically, and MUST treat a missing or malformed session file as no session rather than trusting it.

#### Scenario: A malformed session is ignored

- **WHEN** the stored session file is not a valid task list
- **THEN** the planner builds a fresh plan instead of failing

### Requirement: The gap report measures observed evidence, not the plan

The system SHALL compare the evidence kinds the plan asked for against the evidence kinds retrieval actually returned, and MUST NOT score the plan against itself.

#### Scenario: A requested kind that retrieval never returned is a gap

- **WHEN** the plan asked for proof evidence and retrieval returned none
- **THEN** the gap report names that missing kind
