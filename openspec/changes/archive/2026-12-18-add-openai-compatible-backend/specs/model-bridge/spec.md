# Spec Delta

## ADDED Requirements

### Requirement: A generic OpenAI-compatible server is a registered backend

The system SHALL register a backend for any OpenAI-compatible server that reads the model listing, demonstrates vision with the probe image and probes embeddings, without requiring a vendor-specific endpoint. Its address MUST come from its own setting.

#### Scenario: A gateway without a native engine endpoint is usable

- **WHEN** the `openai` backend points at a server that serves `/v1/models`, chat and embeddings but no `/api/engine`
- **THEN** preflight reports the listed model with the context the listing states and the capabilities the server demonstrated
