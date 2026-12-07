# domain-model Specification

## Purpose

Defines the shared deterministic vocabulary every other module depends on: typed identifiers, the evidence-first graph shape, genealogical dates and places that preserve uncertainty, and derived tree projection.

## Requirements

### Requirement: Claims are reified and conclusions are derived

The system SHALL store lineage assertions as claim records with role edges to the persons they concern. The store MUST NOT hold a direct parent-child or spouse edge, so competing hypotheses coexist as separate claims, and the displayed tree MUST be derived from claim status rather than stored as structure.

#### Scenario: Competing parentage stays visible

- **WHEN** two claims assert different parents for the same child and both are proven
- **THEN** the derived projection marks the child as unresolved conflict and renders both candidate parents

#### Scenario: A rejected claim leaves the tree

- **WHEN** a claim's status is rejected or its band falls below the projection threshold
- **THEN** no edge is derived from that claim

### Requirement: Identifiers are typed and validated

The system SHALL issue identifiers with a type prefix and a UUID v7 payload, and MUST reject an identifier whose prefix does not match the entity type it is used for.

#### Scenario: A person id cannot address a source

- **WHEN** a source repository call receives an identifier prefixed for a person
- **THEN** parsing fails with an invalid-id error before any row is read

### Requirement: Genealogical dates preserve uncertainty

The system SHALL represent dates with an explicit qualifier (exact, about, before, after, between, from/to, interpreted), a calendar marker for pre-Gregorian records and separate known/unknown components. Comparison MUST return a three-valued relation (consistent, conflicting, indeterminate) and MUST NOT invent a missing day or month.

#### Scenario: An approximate year is not narrowed

- **WHEN** a record states only an approximate year
- **THEN** the parsed date keeps year precision and the about qualifier, and formatting round-trips it

#### Scenario: Two undated assertions are not a conflict

- **WHEN** two dates carry no comparable component
- **THEN** the comparison is indeterminate rather than conflicting

### Requirement: Place identity is authority-backed with dated jurisdiction

The system SHALL identify a place by an authority identifier (Wikidata QID) plus a label, and MUST keep an unresolved place string as a candidate that never joins resolved places. Jurisdiction assertions MUST carry a year span, and an open end MUST be reported as an assumption rather than as a fact.

#### Scenario: An unresolved string stays a candidate

- **WHEN** a place string has no authority match
- **THEN** it is stored as a candidate and excluded from joins that require identity

#### Scenario: A parish moves between municipalities

- **WHEN** the same parish belongs to one municipality before a transfer year and another after it
- **THEN** containment answers by the year of the question instead of reporting a contradiction

### Requirement: Writes are append-only and auditable

The system SHALL record a provenance event for every mutation, carrying actor, action, entity, timestamps and the before/after state, and MUST tombstone superseded records instead of deleting them.

#### Scenario: Updating a person records the change

- **WHEN** a person's name is updated
- **THEN** a provenance event is appended with the prior and new state

#### Scenario: Deletion is a tombstone

- **WHEN** a person is removed through the application
- **THEN** the row is marked tombstoned and remains readable in history
