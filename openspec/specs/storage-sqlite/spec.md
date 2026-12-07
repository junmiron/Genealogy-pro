# storage-sqlite Specification

## Purpose

Holds the research record in a single SQLite database: schema evolution, guarded repositories, an append-only provenance log, derived search indexes, backups that restore without loss, and read-only graph traversal.

## Requirements

### Requirement: SQLite is the system of record

The system SHALL keep all research data in a SQLite database opened in WAL mode with foreign keys enforced. Initialization MUST create the database and apply every pending migration in version order, and an already-applied migration MUST be verified by checksum rather than reapplied.

#### Scenario: Init creates a fully migrated database

- **WHEN** the database file does not exist
- **THEN** initialization creates it and applies every migration exactly once

#### Scenario: An edited migration is refused

- **WHEN** a migration file that already ran changed on disk
- **THEN** migration fails with an integrity error before touching the schema

### Requirement: Repositories enforce provenance invariants

The system SHALL reject at the repository layer any write that breaks the evidence chain: evidence without a source, a claim without evidence, and a proven claim without a complete provenance path. Conflicting evidence and duplicate candidates MUST remain storable.

#### Scenario: A claim cannot be stored without evidence

- **WHEN** a caller records a claim that references no evidence
- **THEN** the repository refuses the write

#### Scenario: Proven without a full path is refused

- **WHEN** a caller records a proven claim whose provenance path is incomplete
- **THEN** the repository refuses the write

### Requirement: Provenance history is append-only

The system SHALL append a provenance event for every mutation and MUST reject an attempt to rewrite or remove an existing event. Superseded records are tombstoned, and a snapshot MUST be readable as a database of its own.

#### Scenario: History survives a backup

- **WHEN** the database is snapshotted and the copy is opened
- **THEN** the provenance events are present and the schema version matches the source

### Requirement: Search indexes are derived and rebuildable

The system SHALL maintain full-text search through FTS5 tables that hold no independent research data, so a backup can omit them and rebuild them from the records.

#### Scenario: Search still answers after an index rebuild

- **WHEN** the search tables are dropped and rebuilt from stored records
- **THEN** the same seeded queries return the same matches

### Requirement: Graph reads are read-only and bounded

The system SHALL answer ancestor, descendant and claim-explanation reads from stored claims and evidence without writing, through the storage-side `GraphStore` implementation.

#### Scenario: Ancestor walk returns edges with evidence counts

- **WHEN** an ancestor query runs against a seeded tree
- **THEN** each returned edge carries its band and evidence count and no table is modified

#### Scenario: Deep traversal stays inside its budget

- **WHEN** ancestors are walked to depth eight over a large seeded corpus
- **THEN** p95 latency stays under 400 ms

### Requirement: A database records its bound region pack

The system SHALL persist which region pack a database is bound to, MUST validate a pack before binding it, and MUST leave shipped defaults in place when no pack is bound.

#### Scenario: Binding a pack is validated first

- **WHEN** the user binds a region pack that fails validation
- **THEN** the binding is refused and the previous binding is unchanged
