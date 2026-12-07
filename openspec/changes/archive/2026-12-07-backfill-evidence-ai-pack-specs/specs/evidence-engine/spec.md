# Spec Delta

## Purpose

Turns evidence into one deterministic, explainable confidence number and one proof gate, so the same records always produce the same conclusion and no module can invent its own threshold.

## ADDED Requirements

### Requirement: One versioned policy owns every threshold

The system SHALL read confidence bands, tier scores, component weights and gate conditions from a single versioned policy, and MUST persist the policy version with every score it writes. No other module may define its own band, weight or proven-gate value.

#### Scenario: A stored score names the policy that produced it

- **WHEN** a claim is scored and stored
- **THEN** the row carries the policy version and the component weights that were actually used

#### Scenario: A policy whose weights do not add up is refused

- **WHEN** a policy is constructed from component weights that do not sum to the score scale
- **THEN** construction fails instead of producing a score with no defined range

### Requirement: Scoring is closed-form and deterministic

The system SHALL compute a claim's score as the rounded sum of five weighted components (source quality, independence, corroboration, consistency, event proximity), each in [0, 1]. The best document MUST govern source quality, an unknown document date MUST score 0.40 rather than zero, and an unresolved major conflict MUST drive consistency to zero. The same records and policy MUST always produce the same number.

#### Scenario: Replaying a score gives the same number

- **WHEN** the same evidence set and policy are scored twice, on any machine
- **THEN** both runs return the identical rounded score and component values

#### Scenario: An unresolved major conflict cannot be averaged away

- **WHEN** a claim has an unresolved major contradiction and otherwise strong evidence
- **THEN** its consistency component is zero

#### Scenario: An empty evidence set is refused

- **WHEN** a caller asks for the score of a claim with no supporting evidence
- **THEN** scoring raises rather than returning zero, so unscored and worthless stay distinct

### Requirement: Every explanation is persisted per component

The system SHALL store one row per score component carrying the value and the weight used, and MUST refuse an explanation whose components do not add up to its stated total.

#### Scenario: An explanation that does not add up is refused

- **WHEN** a stored explanation's weighted parts do not sum to its total
- **THEN** the value cannot be constructed

### Requirement: Citation quality outranks source tier

The system SHALL let a quality asserted on the evidence-to-claim link govern that evidence's contribution, overriding the source's tier. An absent assertion MUST stay distinguishable from an asserted zero, and a user-generated or oral source MUST NOT be promoted above its tier by an assertion.

#### Scenario: A primary statement inside a secondary source counts as primary

- **WHEN** a citation carries the highest asserted quality for a claim inside a secondary source
- **THEN** that evidence counts at the asserted quality, not the source's tier

#### Scenario: A tree cannot promote itself to primary

- **WHEN** a user-generated tree citation asserts the highest quality
- **THEN** its contribution stays capped at the tree's own tier score

### Requirement: PROVEN requires the whole gate

The system SHALL set a claim's status to proven only when its score reaches the proven band, at least two distinct sources and two distinct root originals support it, at least one authority-backed source supports it, its provenance path is complete, and it has no unresolved major conflict. Any failure MUST cap the status at highly likely and MUST report every failing condition, not just the first.

#### Scenario: One source cannot prove anything

- **WHEN** a claim scores 96 from a single source
- **THEN** proof is refused and source count is named as the failing condition

#### Scenario: A broken provenance chain blocks proof

- **WHEN** a claim meets every score and count condition but its provenance path is incomplete
- **THEN** proof is refused and the path is named

#### Scenario: Every failing condition is reported at once

- **WHEN** more than one gate condition fails
- **THEN** the refusal names all of them in one answer

### Requirement: Witness counting collapses derivatives onto root originals

The system SHALL count distinct sources for support, but MUST count independent witnesses by walking each source's derivation lineage to its root original so a copy, index or transcription of one record is one witness. A source with no recorded lineage MUST count as its own root, and only sources whose tier can stand as proof MUST satisfy the authority condition.

#### Scenario: Two copies of one register page are one witness

- **WHEN** two sources derive from the same register page and nothing else supports the claim
- **THEN** the independence and authority conditions fail

#### Scenario: An all-tree claim cannot be proven at any score

- **WHEN** a claim scores 96 from user-generated trees and oral history alone
- **THEN** the authority condition fails and the status stays at most highly likely
