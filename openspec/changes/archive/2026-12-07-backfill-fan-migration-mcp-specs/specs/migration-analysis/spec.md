# Spec Delta

## Purpose

Turns movement between places into corridors, clusters and per-person timelines, and places them on a map using a local gazetteer rather than a network lookup.

## ADDED Requirements

### Requirement: Movement becomes corridors and clusters

The system SHALL group migration events into origin-to-destination corridors, MUST cluster repeated migration patterns, and MUST order a person's migration events into a timeline.

#### Scenario: Two people on one route share a corridor

- **WHEN** two people migrated from the same origin to the same destination
- **THEN** one corridor reports both

### Requirement: Geocoding is local and silent about what it cannot place

The system SHALL geocode a place string against a local gazetteer after folding accents, case and punctuation, MUST NOT perform network geocoding, and MUST skip a map row whose place cannot be resolved.

#### Scenario: An unknown place is skipped, not guessed

- **WHEN** a migration place matches no gazetteer entry
- **THEN** no coordinate is invented and the row is left off the map

### Requirement: Map data honours its year bounds

The system SHALL include only events inside the requested year range when bounds are given, and MUST build trajectories and corridors from the grouped movement steps.

#### Scenario: An event outside the range is excluded

- **WHEN** a map is built for a year range that excludes an event
- **THEN** that event does not appear on the map

### Requirement: Migration analysis is read-only

The system SHALL read stored events and places and MUST NOT write to the database, the filesystem or the network.

#### Scenario: Building a map changes nothing

- **WHEN** the world map data is built
- **THEN** no row is written
