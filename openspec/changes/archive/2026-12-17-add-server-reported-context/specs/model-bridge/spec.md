# Spec Delta

## ADDED Requirements

### Requirement: Preflight falls back to context reported by the model listing

When the Strata engine endpoint does not report the loaded model's context length, preflight SHALL use a positive integer context length stated by the server on the `/v1/models` entry (`meta.n_ctx`, or `context_length`; `meta.n_ctx` wins when both are stated). A value reported by `/api/engine` SHALL take precedence over the listing. When neither source states a context length, the report SHALL keep the context unknown and say so.

#### Scenario: Listing supplies the context the engine endpoint does not report

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports that model with context length 262144 and the token budget is sized from 262144 tokens

#### Scenario: Listing meta reports the context through n_ctx

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `meta: {"n_ctx": 131072}` with no `context_length`
- **THEN** preflight reports the model with context length 131072

#### Scenario: Engine context wins over the listing

- **WHEN** `/api/engine` reports 32768 and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports the model with context length 32768

#### Scenario: Neither source states a context length

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry has no context field
- **THEN** preflight reports context length unknown and keeps the note naming `/api/engine`
