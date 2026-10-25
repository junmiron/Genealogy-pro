# ADR-002 — Conclusions are derived: reified claims with role edges, never stored lineage

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Tasks:** 0.2, 0.6, 0.8
**Spec:** §4 ("Reified claims are mandatory"), §3 AD-5 · **Code:** `domain/graph.py`,
`storage/graph_store_sqlite.py`, `storage/migrations/0001_initial_schema.sql`

## Context

Most genealogy software stores parentage directly (`person.parent_id`, or GEDCOM's `FAM` record). It
is fast to read and it is the wrong shape for research: the moment two sources disagree about a
grandfather, the storage layer has already chosen one answer and overwritten the other. The v3 domain
model — kept essentially unchanged because it is correct — makes every conclusion derived instead.

## Decision

**There is no child-of edge anywhere in the schema.** A parent-child assertion is a `Claim` with role
edges:

- `claim_role` connects a claim to the child and to each candidate parent; `event_participant` does the
  same for events. One pattern serves both, so marriage, witness and godparent need no direct person
  edges.
- The tree is a **projection**: traversal asks which claims assert a link, filtered by an explicitly
  supplied status policy (`statuses` is a required keyword argument — "which conclusions draw the tree"
  is policy, not a storage default).
- Competing parents from two claims both come back and **no winner is chosen**. A self-parent claim
  yields no edge. Roles outside `LineageRole` are ignored rather than interpreted, so a marriage
  claim's spouse edges cannot be misread as parenthood.
- **No dedicated `migration` table**, even though SPEC §4 lists `Migration`: a migration is
  `Claim(claim_type='migration')` plus an `Event`. A separate table would open a second,
  lineage-first path for the same fact.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| `parent_id` columns | Two rival fathers cannot coexist; per-edge provenance becomes impossible; every import silently adjudicates. |
| Materialised tree table (cache the projection) | A second source of truth that drifts from the claims it came from, and a cache invalidation problem invented to avoid a solved query cost. |
| GEDCOM `FAM` as a domain entity | A vendor's record shape leaking into the model: families are asserted by documents, so they belong on the evidence side, not as primary objects. |

## Consequences

- Every tree read pays a recursive CTE. Measured against SPEC §13 (depth-8 ancestor walks, p95 <
  400 ms): **p50 0.9 ms / p95 1.7 ms** over 9,488 persons and 12,537 role edges — the cost is real
  and irrelevant at this scale. Cycles are stopped by carrying a visited path inside the recursion,
  because a depth cap cannot stop a loop that fits inside two generations.
- The UI must render competing parentage as *unresolved conflict* rather than picking a parent
  (Task 1.4). This is the point of the decision, not a limitation of it.
- Nothing writes `claim_role` rows yet: fixtures insert them directly until the GEDCOM importer and
  manual capture arrive in M1, which is also where spouse/witness/godparent role vocabulary lands.
- Reads that want "the tree" must name the statuses they accept. That friction is deliberate; a
  defaulted filter would decide proof policy inside storage.
