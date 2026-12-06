# domain

## Overview
`genealogy_pro.domain` defines the core deterministic domain model used across the project: IDs, enums, dates/places, entities, graph interfaces, and scoring primitives. It is the shared vocabulary for storage, evidence, import, review, and UI layers.

## Interface
- IDs: `IdPrefix`, `InvalidIdError`, `new_id`, `parse_id`, `is_valid_id`, `prefix_of`, `uuid7`. [`ids.py:*`]
- Enums: confidence/status/proposal/claim/source/event/role/comparison/severity/provenance enums and `ProofGate`. [`enums.py:*`]
- Dates: calendar/precision/qualifier types, `CalendarDate`, ranges/periods/dual/unparsed date models, `parse`-adjacent helpers like `compare_dates`, `extent_of`, `contains_year`, `anchor_of`, `timeline_sort_key`. [`dates.py:*`]
- Places: `JurisdictionAssertion`, `PlaceKey`, `PlaceCandidate`, `ResolvedPlace`, place conflict/join helpers. [`places.py:*`]
- Entities: core dataclasses (`Person`, `Source`, `Evidence`, `Claim`, `ClaimRole`, `Event`, `Place`, `MediaObject`, `ProposedEvidence`, `Contradiction`, `ProvenanceEvent`, `ResearchQuestion`, `ResearchTask`, etc.). [`entities.py:*`]
- Graph contract: `LineageEdge`, `SupportedBy`, `ClaimExplanation`, `GraphStore` protocol. [`graph.py:*`]
- Scoring: `round_half_up`, `ComponentScore`, `ComponentScores`. [`scoring.py:*`]
- Text helpers: `fold_accents`, `canonical_token`. [`text.py:*`]

## Invariants
- Domain IDs are typed/prefixed and validated (`PRS-`, `SRC-`, `CLM-`, etc.). [`ids.py:IdPrefix`, `ids.py:parse_id`]
- Date/place logic is deterministic and represents uncertainty explicitly (ranges/qualifiers/tri-state/comparison results). [`dates.py:*`, `places.py:*`, `enums.py:TriState`]
- Graph access is abstracted via `GraphStore` protocol; storage implementations satisfy it. [`graph.py:GraphStore`]

## Side Effects
- No I/O side effects; domain modules are pure data/logic definitions.

## Verification
- Run: `pytest`
