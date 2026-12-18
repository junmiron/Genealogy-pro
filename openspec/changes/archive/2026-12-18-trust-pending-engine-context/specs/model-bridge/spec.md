# Spec Delta

## MODIFIED Requirements

### Requirement: Preflight falls back to context reported by the model listing

Preflight SHALL use a positive integer context length stated by the `/v1/models` entry (`meta.n_ctx` wins over `context_length`) when `/api/engine` does not report one. A context length from `/api/engine` SHALL take precedence over the listing only when the answer states `engine.running` as the boolean `true`. When no source states a length, the report SHALL keep the context unknown and say so.

#### Scenario: Listing supplies the context the engine endpoint does not report

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports that model with context length 262144 and the token budget is sized from 262144 tokens

#### Scenario: Listing meta reports the context through n_ctx

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `meta: {"n_ctx": 131072}` with no `context_length`
- **THEN** preflight reports the model with context length 131072

#### Scenario: Engine context wins over the listing

- **WHEN** `/api/engine` reports `engine.running: true` and `ctx.length` 32768, and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports the model with context length 32768

#### Scenario: Neither source states a context length

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry has no context field
- **THEN** preflight reports context length unknown and keeps the note naming `/api/engine`

## ADDED Requirements

### Requirement: A pending engine context is not trusted over the listing

When `/api/engine` states a context length but does not state `engine.running` as the boolean `true`, the length is a pending setting that may exceed the loaded window. Preflight SHALL then use the listing's `meta.n_ctx` when stated; otherwise the smaller of the engine value and the listing's `context_length` when both are stated; otherwise the engine value alone, with a note that it is unconfirmed.

#### Scenario: A pending engine value larger than the listing is not used

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry reports `context_length: 32768`
- **THEN** preflight reports the model with context length 32768

#### Scenario: A pending engine value smaller than the listing is kept

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 32768, and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports the model with context length 32768

#### Scenario: The listing's runtime window beats a pending engine value

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry reports `meta: {"n_ctx": 65536}`
- **THEN** preflight reports the model with context length 65536

#### Scenario: Only a pending engine value is stated

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry states no context
- **THEN** preflight reports the model with context length 131072 and the note says the value is unconfirmed

#### Scenario: An engine answer without a running flag is not confirmed

- **WHEN** `/api/engine` reports `ctx.length` 131072 with no `engine.running` and the `/v1/models` entry reports `context_length: 32768`
- **THEN** preflight reports the model with context length 32768
