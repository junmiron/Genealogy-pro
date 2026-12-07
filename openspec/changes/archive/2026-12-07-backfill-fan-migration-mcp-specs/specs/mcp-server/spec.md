# Spec Delta

## Purpose

Exposes the graph to a local agent over stdio with four read-only tools, so another program can ask what the evidence says without being able to change it.

## ADDED Requirements

### Requirement: The server exposes exactly four read-only tools

The system SHALL serve JSON-RPC over stdio with four tools — search, tree, evidence and explain — backed by the same retrieval and graph reads the application uses, and MUST NOT expose any tool that writes.

#### Scenario: A tool call returns stored answers

- **WHEN** the search tool is called
- **THEN** it returns the retrieval package with its budget and refusal fields

#### Scenario: The MCP layer has no write path

- **WHEN** the MCP handlers are inspected
- **THEN** every one of them calls a read operation only

### Requirement: Unknown tools and notifications follow the protocol

The system SHALL answer an unknown tool name with the JSON-RPC method-not-found error, and MUST send no response to a notification.

#### Scenario: An unknown tool is refused by the protocol

- **WHEN** a request names a tool that is not declared
- **THEN** the response is a method-not-found error

#### Scenario: A notification gets no answer

- **WHEN** a request carries no id
- **THEN** nothing is written back

### Requirement: A missing database is initialized before serving

The system SHALL create and migrate the database at the supplied path when it does not exist, then serve reads only.

#### Scenario: A first run against a missing file serves

- **WHEN** the server starts with a path that does not exist
- **THEN** the database is created and migrated before the first request is answered
