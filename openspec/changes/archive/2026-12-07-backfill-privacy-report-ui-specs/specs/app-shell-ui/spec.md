# Spec Delta

## Purpose

Hosts the workspace: one loopback server that serves the API and the built browser app, where every screen reads the same answer the CLI prints and nothing in the browser decides anything.

## ADDED Requirements

### Requirement: One loopback server serves the API and the app

The system SHALL serve the HTTP API and the built frontend from a loopback address with a single command, MUST migrate the database at startup through the same idempotent path as initialization, and MUST answer the API alone when no frontend build exists.

#### Scenario: A fresh database is migrated at startup

- **WHEN** the server starts against a database created by an older schema
- **THEN** it applies the pending migrations before answering

#### Scenario: No build is a supported state

- **WHEN** the frontend has not been built
- **THEN** the API answers and the server says the app is unavailable

### Requirement: No route computes a verdict

The system SHALL answer every read by calling the same view module the CLI calls, MUST NOT place adjudication logic in a route or a frontend component, and MUST NOT accept the confidence band floor as a request parameter.

#### Scenario: The browser cannot lower the band floor

- **WHEN** a request supplies a band or threshold parameter
- **THEN** it has no effect on the answer

#### Scenario: Review decisions use one door

- **WHEN** a review decision is submitted
- **THEN** it goes through the queue route and the same refusal sentences the CLI prints

### Requirement: One connection per request survives concurrency

The system SHALL open one database connection per request, close it at the end, and MUST serve concurrent requests without errors on a connection created for a different worker thread.

#### Scenario: Concurrent requests do not fail

- **WHEN** several requests are served at the same time by real uvicorn
- **THEN** every one of them answers without a server error

### Requirement: Deterministic reads stay inside their budget

The system SHALL answer a person page, a timeline, a tree of up to five hundred nodes and a provenance chain at p95 under two hundred milliseconds.

#### Scenario: A 500-node page reads inside 200 ms

- **WHEN** the person page is read for a five-hundred-node tree
- **THEN** p95 latency stays under two hundred milliseconds
