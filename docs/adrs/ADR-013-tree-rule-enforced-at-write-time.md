# ADR-013 — the tree rule gets write-time enforcement

**Status:** Accepted (ratified by user delegation, 2026-10-25) · **Date:** 2026-10-26 · **Tasks:** slice
between 1.4 and 1.5 (D-2)
**Spec:** §5 ("Other single-valued thresholds" — tree-source promotion; "Status gate"), §12 (ask-first on
gate conditions) · **Code:** `domain/enums.py` (`ProofGate.min_authority_backed_sources`),
`storage/repositories.py` (`proof_check`)

## Context

SPEC §5 says, in its threshold table: "A T4 user-generated tree record can never by itself satisfy
`PROVEN`; it enters as `HYPOTHESIS` until a civil/parish/archive source corroborates." Task 1.3 surfaced
that sentence as an advisory finding (`validation.tree_source_promotion()`, ADR-010) — but findings are
advice, and nothing enforced the rule at write time. The gate's five conditions had no notion of *which*
sources counted, only how many.

Under the ratified weights this hole is invisible: an all-tree claim caps at 78, far below `proven`'s 95,
so no outcome ever looks wrong — which is precisely why behaviour tests could never catch it. But Task 1.1
made weights pack-overridable (`with_weights`), and a pack that re-weighted `source_quality` upward could
let hearsay reach 95 and pass every gate condition: the rule would then be enforced only by arithmetic
that happens to be at one particular value, not by the gate itself. A rule only the score enforces stops
being enforced the moment a pack re-weights.

D-2 was raised as §12 ask-first in Task 1.3's ledger entry with this exact fix proposed; the user ratified
it by delegation ("make a decision based on best practices", 2026-10-25).

## Decision

- **`ProofGate` gains `min_authority_backed_sources = 1`** (`domain/enums.py`). The number lives with the
  other gate counts because storage enforces them on every write and CAPABILITY-MAP forbids
  `storage-sqlite` importing the evidence engine — the band table already set that precedent.
- **`proof_check()` counts distinct live supporting sources whose tier can stand on its own as proof**
  (`SourceTier.can_alone_establish_proof`). The tier list is bound from the enum into the SQL rather than
  written into it, so the vocabulary keeps one home; `ProofCheck` carries `authority_backed_source_count`
  and `failures()` names the condition in §5's order.
- **SPEC §5's gate block now lists the sixth condition**, moving the rule from threshold table to enforced
  gate without changing its meaning: trees and oral histories may corroborate, never stand alone.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Enforce via score only (status quo) | Invisible under default weights and breakable by a pack override. A rule whose enforcement depends on arithmetic staying at one value is not enforced; the hole could never be caught by behaviour tests because nothing observable changes until it is too late. |
| Refuse T4/T5 sources entirely at write time | §5 says trees enter as `HYPOTHESIS` and corroborate (AD-9 "trust but verify"); QUAY 1 "weak data" exists precisely for real pointers inside user trees. Refusing them would lose information the importer is built to keep. |
| Put the count in `evidence/policy.py` | CAPABILITY-MAP forbids storage importing the evidence engine; normative gate numbers live in `domain`, where every module may read them and none may redefine them. |

## Consequences

- **Under default weights nothing observable changes** (all-tree claims cap at 78). The condition is a
  backstop against pack re-weighting, which is why it can only be pinned by asserting on the check's field
  and failure text — an all-tree claim at score 95 must fail *only* this condition, and one authority-issued
  source among trees must clear it. Both are tested in `tests/integration/test_provenance_invariants.py`.
- **A source with an unknown tier word matches no authority tier** and therefore cannot satisfy the
  condition: a mangled restore fails closed in the direction that matters (it can never smuggle hearsay
  through the gate), even though the older witness counts do not validate tier vocabulary.
- **The gate now has six conditions.** `test_the_gate_reports_every_failing_condition_at_once` still pins
  four because its fixture's single PRIMARY source satisfies the new one — the pin was checked, not bumped.
- **D-1 remains ratified but deferred** (recorded in the ledger): what a conflict adjudicated *against* a
  claim costs it needs a fifth consistency value or a new gate condition scoped to claims named on the
  non-preferred side; nothing on the shortest path resolves conflicts yet, so that condition would be dead
  code until Task 1.15 / the review queue exists.
