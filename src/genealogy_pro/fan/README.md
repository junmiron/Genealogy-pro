# fan

## Overview
`genealogy_pro.fan` builds a read-only "friends, associates, and neighbours" (FAN) view from genealogy claims. It finds people named together on the same non-tombstoned claim through associate roles (witness/godparent/sponsor/neighbour/travel_associate), scores how often a pair appears together, and derives an ego network or connected components for that associate graph.

## Interface
- `ASSOCIATE_ROLES` (`frozenset[str]`): associate role names treated as FAN links (`witness`, `godparent`, `sponsor`, `neighbour`, `travel_associate`). [`__init__.py:ASSOCIATE_ROLES`]
- `HYPOTHESIS_THRESHOLD` (`int`, `70`): minimum score intended for a FAN hypothesis to enter the identity queue. [`__init__.py:HYPOTHESIS_THRESHOLD`]
- `BANDS` (`tuple[tuple[int, str], ...]`): score floors/labels (`proven`, `highly_likely`, `probable`, `possible`, `speculative`). [`__init__.py:BANDS`]
- `band_for_score(score: int) -> str`: maps a numeric score to a band label. [`__init__.py:band_for_score`]
- `AssociatePair` (frozen dataclass): pair record (`person_a_id`, `person_b_id`, `score`, `band`, `source_ids`, `role`). [`__init__.py:AssociatePair`]
- `EgoNetwork` (frozen dataclass): root person, depth, and associate pairs within that network. [`__init__.py:EgoNetwork`]
- `Community` (frozen dataclass): connected-component members and size. [`__init__.py:Community`]
- `extract_associates(db_path: Path) -> list[AssociatePair]`: reads associate claim roles, forms subject/associate pairs, and scores pair repetition. [`__init__.py:extract_associates`]
- `ego_network(db_path: Path, root_person_id: str, depth: int = 2) -> EgoNetwork`: BFS expansion from a root person over extracted associate pairs. [`__init__.py:ego_network`]
- `communities(db_path: Path) -> list[Community]`: connected components over the associate adjacency graph. [`__init__.py:communities`]

## Invariants
- Only claim-role rows whose role is one of the five associate roles are considered, and only claims with `tombstoned_at IS NULL` are used. [`__init__.py:ASSOCIATE_ROLES`, `__init__.py:extract_associates`]
- An associate pair is the claim subject plus a different person named on that claim; pair IDs are stored in sorted order `(a, b)`. [`__init__.py:extract_associates`]
- Pair score is `min(100, int(100 * len(sources) / max_sources))`, where `sources` are the claim IDs collected for that pair and `max_sources` is the largest pair source count seen (default `1`). [`__init__.py:extract_associates`]
- Pair `band` is derived from `band_for_score(score)` using `BANDS` thresholds. [`__init__.py:band_for_score`, `__init__.py:BANDS`, `__init__.py:extract_associates`]
- `ego_network` and `communities` build adjacency from `extract_associates(db_path)` results (undirected A<->B edges) before traversal. [`__init__.py:ego_network`, `__init__.py:communities`]

## Side Effects
- Opens a SQLite connection via `connect(db_path)` and executes read-only `SELECT` queries against `claim_role`/`claim`; closes the connection on completion. [`__init__.py:extract_associates`, `__init__.py:connect`]
- No file writes, network calls, or database mutations in this module. [`__init__.py:extract_associates`, `__init__.py:ego_network`, `__init__.py:communities`]

## Verification
- Run: `pytest`
