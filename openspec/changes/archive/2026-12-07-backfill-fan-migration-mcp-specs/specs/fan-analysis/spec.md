# Spec Delta

## Purpose

Reads the associates around a person — witnesses, godparents, sponsors, neighbours, travel companions — and shows how often they appear together, without inventing a relationship.

## ADDED Requirements

### Requirement: FAN links come only from associate roles on live claims

The system SHALL form an associate pair from a claim's subject and a different person named on the same claim, and MUST consider only the associate roles (witness, godparent, sponsor, neighbour, travel companion) on claims that are not tombstoned. Pair identity MUST be order-independent.

#### Scenario: A witness becomes a link

- **WHEN** two people are named on one live claim as subject and witness
- **THEN** they form one associate pair

#### Scenario: A retired claim contributes nothing

- **WHEN** the only claim naming a pair has been tombstoned
- **THEN** the pair does not appear

### Requirement: Repetition is scored against the strongest pair

The system SHALL score each pair by how many claims it appears on relative to the most-seen pair, capped at one hundred, and MUST derive a band from that score.

#### Scenario: The strongest pair scores one hundred

- **WHEN** a pair appears on more claims than any other pair
- **THEN** its score is one hundred and its band is the top band

### Requirement: Networks are derived and read-only

The system SHALL derive an ego network by breadth-first expansion from a root person and connected components over the same associate graph, and MUST NOT write to the database, the filesystem or the network.

#### Scenario: An ego network stops at its depth

- **WHEN** an ego network is requested at depth two
- **THEN** no pair beyond two hops from the root is included

#### Scenario: Reading FAN data changes nothing

- **WHEN** an ego network or community list is built
- **THEN** no row and no file is written
