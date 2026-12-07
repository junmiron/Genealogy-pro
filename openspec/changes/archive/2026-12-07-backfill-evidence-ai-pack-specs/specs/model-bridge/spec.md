# Spec Delta

## Purpose

Talks to whichever local model server is running, behind one provider-neutral client, and keeps the model on the proposing side of the line: capability probing, bounded requests, citation checks, and a read-only door to the database.

## ADDED Requirements

### Requirement: One provider-neutral client behind a registry

The system SHALL serve every AI call through a single OpenAI-compatible client resolved from a backend registry. No module outside the registry MUST branch on a provider name, each backend MUST read only its own address setting, and an unknown backend name MUST fail as a typo naming the valid choices.

#### Scenario: An unknown backend names the valid choices

- **WHEN** a caller selects a backend id that is not registered
- **THEN** the request fails with the registered ids in the message

#### Scenario: A backend reads only its own address

- **WHEN** the Strata backend is resolved
- **THEN** its address comes from the Strata setting and the LM Studio setting is never consulted

### Requirement: Preflight reports what the loaded server can actually do

The system SHALL probe the selected server and report reachability, the loaded model, its context length, whether vision is available and whether embeddings work. An unreachable server MUST be reported as a state rather than raised as an error, a capability-blind server MUST NOT be described as vision-capable, and the probe MUST NOT write to the database.

#### Scenario: A server with no model loaded is reported as off

- **WHEN** preflight reaches a server that has no model loaded
- **THEN** the report says the AI layer is off and names the reason

#### Scenario: Preflight leaves the database untouched

- **WHEN** preflight runs against a workspace database
- **THEN** no row is written and no table changes

### Requirement: The AI layer cannot write conclusions

The system SHALL give the AI layer only read-only database access, so model output cannot become a claim, a status or a person without passing the human review queue.

#### Scenario: A model answer cannot become a claim directly

- **WHEN** AI output is produced for a document
- **THEN** it lands outside the conclusion tables, awaiting review, and any attempt to write through the AI layer's connection fails inside the database

### Requirement: No fabricated citations

The system SHALL validate generated text against the identifiers and values supplied in its input package, and MUST refuse output that names a record, person, place or date the package never contained.

#### Scenario: A draft citing an unknown document is refused

- **WHEN** a draft names a document that the evidence package did not supply
- **THEN** the draft is refused rather than shown

#### Scenario: A conclusion is not called proven by the model

- **WHEN** a draft describes an unproven conclusion as proven
- **THEN** the draft is refused

### Requirement: One request in flight, cancellable, bounded

The system SHALL allow one chat request per loaded model slot and MUST abandon a cancelled run without producing a result. A run cancelled before the request MUST NOT reach the model.

#### Scenario: A run cancelled before the request never reaches the model

- **WHEN** a draft is cancelled before the transport is called
- **THEN** the model is never asked

#### Scenario: A half-finished answer is discarded

- **WHEN** a run is cancelled while the model is answering
- **THEN** no draft is returned

### Requirement: Token budgeting truncates explicitly

The system SHALL size every request to the loaded model's context and MUST truncate by an explicit priority order that returns the list of omitted evidence instead of dropping it silently. The conclusion under argument MUST NOT be the first item dropped.

#### Scenario: A small window names what it dropped

- **WHEN** the evidence package exceeds the model's window
- **THEN** the answer carries the list of omitted evidence and the conclusion itself survives

### Requirement: Deterministic where possible, AI-optional always

The system SHALL run extraction and drafting at temperature zero and MUST record the prompt and model id with each result, so a conclusion can be reproduced or re-run after a model change. Every AI feature MUST have a deterministic surface that works with the model server off.

#### Scenario: Drafting at any other temperature is refused

- **WHEN** a draft is requested with a non-zero temperature
- **THEN** the request is refused

#### Scenario: The app works with the bridge off

- **WHEN** the model server is unreachable
- **THEN** every deterministic surface still runs and the AI surfaces state what is off
