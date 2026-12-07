# Spec Delta

## Purpose

Reaches free archival sources through one contract, politely and reproducibly, and brings back references a researcher can act on without letting a connector write a single conclusion.

## ADDED Requirements

### Requirement: One provider contract covers every archive

The system SHALL expose each archive through a common contract declaring its capabilities, a search call, a fetch call and a rate limit, and MUST report failures through typed errors (configuration, unavailable, protocol, not found, invalid reference) rather than generic ones.

#### Scenario: A provider that cannot answer says why

- **WHEN** an archive is down or returns an unexpected shape
- **THEN** the error names the failure kind instead of surfacing a raw transport exception

### Requirement: Only free, terms-checked sources are registered

The system SHALL register only sources whose terms allow the access, MUST carry the terms check and access tier with each registration, and MUST NOT use paid or credentialed archive APIs.

#### Scenario: The shipped adapter declares its terms check

- **WHEN** the provider list is printed
- **THEN** each entry carries its terms check and access tier

### Requirement: Access is rate-limited, cached and fixture-pinned

The system SHALL mediate every provider request through a rate limiter and a cache, MUST respect the provider's stated request ceiling, and MUST pin the adapter's parsing against recorded contract fixtures.

#### Scenario: The request ceiling is enforced

- **WHEN** more requests are issued than the provider allows per second
- **THEN** the limiter delays them rather than exceeding the ceiling

#### Scenario: Recorded responses still parse

- **WHEN** the recorded provider fixture is replayed
- **THEN** the adapter returns the same references it returned when recorded

### Requirement: A connector never writes a conclusion

The system SHALL return normalized discovery results only, and MUST NOT create a claim, an
evidence row or a person from a connector result.

#### Scenario: A fetch returns a reference, not a conclusion

- **WHEN** a record is fetched from a provider
- **THEN** the result is a reference and its extracted fields, with no row added to the conclusion tables
