# ADR-035: M5 Fan-Analysis and Migration-Analysis

**Status:** Draft (design, awaiting owner approval)  
**Date:** 2026-11-20  
**Owner:** Genealogy Pro team  

---

## Context

M1–M4 delivered the core: identity resolution, archive connectors, retrieval, and
the research planner.  M5 is the "association" mode: it builds clusters of related
people from the existing graph and evidence, scores the strength of those
associations, and reconstructs migration corridors (Galicia→Argentina first).

The requirement set for M5 (SPEC §1, CAPABILITY-MAP.md):

* **Fan-analysis** — associates (witness, godparent, neighbour, travel companion),
  repetition scoring, ego networks, community detection, FAN-derived hypotheses.
* **Migration-analysis** — Galicia→Argentina corridor: routes, passenger manifests,
  departure/arrival/settlement inference, chain-migration clusters, migration timelines.
* **Read-only MCP server** exposing the four tools, usable from LM Studio chat against
  a real database (SPEC §1, M5–M6).

No design document for M5 exists yet, so this ADR records the decision.

---

## Decision

### Fan-analysis architecture

* **Associates** are derived from existing data, not stored as new facts:
  * A witness/godparent link is a `claim_role` row with a role outside the lineage
    vocabulary (`witness`, `godparent`, `sponsor`) attached to a `claim` of type
    `BAPTISM`/`MARRIAGE`/`BURIAL`.
  * A neighbour link comes from co-occurrence in the same `source` (two people named
    in the same parish register entry).
  * A travel-companion link comes from co-occurrence in a `source` of type
    `PASSENGER_MANIFEST`.
* **Repetition scoring** — each associate pair gets a score based on how many
  independent sources name them together.  Score bands mirror SPEC §5 (proven /
  highly likely / probable / possible / speculative) so FAN hypotheses carry the
  same vocabulary as lineage conclusions.
* **Ego networks** — for a given person, the set of associates within N hops,
  rendered as a subgraph.  Uses the existing `GraphStore` traversal pattern.
* **Community detection** — connected components over the associate graph, with
  component sizes reported as counts (no percentages, SPEC §14).
* **FAN-derived hypotheses** — when repetition scoring crosses the manual-review
  threshold (70), a `MergeCandidate` is created in the identity queue, so a human
  decides whether the association is real.  The system never auto-merges.

### Migration-analysis architecture

* **Corridor model** — a directed graph of places (origin → port → destination)
  with people as edges.  Built from `source` rows tagged with origin/destination
  places and from passenger-manifest extracts.
* **Chain-migration clusters** — groups of people who departed in the same window
  from the same origin to the same destination, identified by shared surname or
  shared origin place.
* **Migration timelines** — per-person chronology of departure/arrival/settlement,
  rendered from existing `source` and `evidence` rows.
* **Read-only**: migration-analysis never writes claims, evidence, or person merges.
  It produces reports and hypotheses only.

### Layering

* `src/genealogy_pro/fan/` — associate extraction, repetition scoring, ego networks,
  community detection.  Depends on `domain/`, `storage/`.  No imports from `app/`,
  `ai/`, or `providers/`.
* `src/genealogy_pro/migration/` — corridor model, chain-migration clusters,
  migration timelines.  Depends on `domain/`, `storage/`, `fan/`.
* `src/genealogy_pro/mcp/` — read-only MCP server exposing `search`, `tree`,
  `evidence`, `explain`.  Depends on `domain/`, `storage/`.  No writes.
* Tests: `tests/unit/fan/`, `tests/unit/migration/`, `tests/unit/mcp/`,
  `tests/integration/test_fan_*.py`, `tests/integration/test_migration_*.py`.

### SPEC §11 coverage floors

New guarantee-bearing packages, so floors land in the same change:
* `fan/` — 95 % (hypotheses must be reproducible)
* `migration/` — 95 % (corridor claims are evidence, not guesses)
* `mcp/` — 75 % (read-only surface, lower risk)

### Layering test

`tests/unit/test_layering.py` gains boundary rules:
* `fan/` must not import `ai/`, `providers/`, `app/`, `capture/`.
* `migration/` must not import `ai/`, `providers/`, `app/`, `capture/`.
* `mcp/` must not import `ai/`, `providers/`, `app/`, `capture/`, `fan/`, `migration/`.

### MCP server

* Read-only: exposes `search`, `tree`, `evidence`, `explain` as MCP tools.
* Connects to a real database via `--db` flag (no writes).
* Usable from LM Studio chat against a real database.
* No model calls, no network.

---

## Alternatives considered

1. **Store associates as first-class entities** — rejected.  Associates are derived
   from existing evidence; storing them as facts would create a second truth source
   that could drift from the evidence.  The graph is the truth; associates are a view.
2. **Use a graph database (Neo4j)** — rejected.  SQLite recursive CTEs already
   handle the traversal; adding a dependency for community detection is premature
   (SPEC §13: no premature abstraction).
3. **Auto-merge on high repetition score** — rejected.  SPEC §4: no auto-merge ever.
   FAN hypotheses go through the identity queue for human review.

---

## Acceptance criteria (SPEC §14-style)

1. `gpro fan ego-network <person>` returns an associate list with scores and bands.
2. `gpro fan communities` returns connected components with sizes (counts, no percentages).
3. `gpro migration corridor <origin> <destination>` returns a route with people and dates.
4. `gpro migration chain-migration <origin>` returns clusters with shared surname/origin.
5. FAN hypotheses above the manual-review threshold appear in the identity queue.
6. The MCP server responds to `search`, `tree`, `evidence`, `explain` over a real database.
7. All code passes `ruff`, `mypy`, `pytest`, and SPEC §11 floors.
8. Layering test passes with the new boundary rules.

---

## Open items

* Exact repetition-scoring weights — to be validated with the acceptance suite.
* Passenger-manifest parsing: depends on archive connectors (M3) providing manifest
  sources.  If no manifest sources exist, migration-analysis degrades to
  place-co-occurrence only.
* MCP transport (stdio vs SSE) — to be decided at implementation time.

---

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| FAN hypotheses flood the identity queue | Medium | Threshold at 70 (manual review), not auto-merge; queue is human-gated |
| Migration corridors are speculative | High — false history | All outputs are reports/hypotheses, never claims; cite sources |
| MCP server leaks write access | High | Read-only by construction; no write paths in the module |
| Community detection is O(N²) | Low — small corpora | N is people, not paths; cap at 10k people |

---

**Status note:** This ADR is a design document.  Implementation requires explicit owner
approval (design-chain approval does not imply implementation consent).  The owner
must approve before any code is written.
