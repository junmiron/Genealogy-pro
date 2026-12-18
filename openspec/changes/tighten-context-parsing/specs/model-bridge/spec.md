# Spec Delta

## ADDED Requirements

### Requirement: A context length is a stated positive integer

The system SHALL read a context length only from a positive integer that is not a boolean, from any backend or endpoint, and MUST report no context when the server states anything else. String settings documented by one endpoint (such as the engine's `128K`) MAY still be parsed by that endpoint.

#### Scenario: A boolean is not a context length

- **WHEN** a model listing or the engine config states `true` for a context field
- **THEN** preflight reports no context from that field
