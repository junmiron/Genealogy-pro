# ADR-019 — The chain's verdict is recomputed at read time; the status stays the record of the decision

Status: accepted (Task 1.14, SPEC §5, §6 rule 4, §10).

## The problem

SPEC §5: "the gate is computed once and stored with the claim". SPEC §6 rule 4: "no live conclusion
may depend on a retired record". Those two sentences collide the moment a witness is retired after
the scoring.

A claim scored 97 in January, marked `PROVEN`, loses one of its two supporting extracts in March.
`claim.status` still says `PROVEN`. A chain that reads the verdict off that column tells a
researcher the line is proven while the evidence standing behind it is one document short —
exactly the failure SPEC §11's invariant suite exists to catch ("no `PROVEN` failing the §5 gate").

Three options:

1. **Trust `claim.status`.** Fast, and it is what §5 literally says is stored. Rejected: the status
   column records a decision made at scoring time, not a fact about the evidence now.
2. **Cache the gate verdict in a column** (`gate_passed`, recomputed on every support change). Rejected:
   retirement can happen through a tombstone in a table the claim row never touches, so the cache
   needs a trigger per dependent table — and a stale cache is a worse lie than a missing one.
3. **Recompute the gate at read time** with `ClaimRepository.proof_check`, which already counts live
   supports, independent sources, authority-backed sources and open conflicts from the rows as they
   stand.

## Decision

The chain reports both, and never conflates them:

- `status` — what a researcher decided, with the audit entries that recorded it.
- `verdict` / `failed_conditions` — what the evidence supports today, in SPEC §5's condition order.

So a line can read `status: PROVEN (decided 2026-01-04)` and `verdict: not proven — 1 of 2
supporting extracts retired`. That is not a contradiction; it is the difference between a decision
and a demonstration, and SPEC §5's whole purpose is to keep them apart.

## Consequences

- The invariant suite (SPEC §11) now has a second place to test the gate: a claim whose support was
  retired must report a failing verdict even though its status column is unchanged.
- Reading a chain costs one traversal plus the gate's own count queries, which §13 already budgets
  under "deterministic read".
- Nothing writes a verdict, so there is no cache to invalidate and no trigger to forget.
