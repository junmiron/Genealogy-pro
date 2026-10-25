# ADR-004 — `PROVEN` requires 95 and two independent root originals

**Status:** Accepted · **Date:** 2026-10-25 (recorded at the M0 checkpoint) · **Tasks:** 0.2, 0.7
**Spec:** §5 ("Status gate"), cited there directly as ADR-004 · **Code:** `domain/enums.py`
(`ConfidenceBand`, `PROOF_GATE`), `storage/repositories.py` (`ClaimRepository.proof_check`)

## Context

v3 defined "PROVEN" four incompatible ways in one document. One place set the promotion threshold at
85 while its own GPS (Genealogical Proof Standard) acceptance criteria required corroboration that 85
could not mean — so a claim could be labelled proven by the score rule and unproven by the method it
claimed to follow. A label that cannot survive being asked "why?" is worse than no label, because it
stops people looking.

## Decision

`PROVEN` requires **all** of (SPEC §5):

```
score >= 95
AND source_count              >= 2      # PROOF_GATE.min_sources
AND independent_source_count  >= 2      # PROOF_GATE.min_independent_originals
AND provenance_complete                = true
AND unresolved_major_conflicts         = 0
```

Any failure caps the claim at `HIGHLY_LIKELY`, and the UI must state **which** condition failed.

- **The threshold is raised from v3's 85 to 95.** This ADR exists because SPEC §12 requires a recorded
  decision for every threshold change, and §5 cites it by number.
- **Band is derived from score**, never accepted from a caller: `ConfidenceBand.from_score`. A stored
  band disagreeing with its stored score was precisely the v3 defect. Asking for
  `ConfidenceBand.PROVEN` *is* asking for 95, so the gate does not restate it.
- **Every number lives in one object** (`PROOF_GATE`, in `domain/enums.py`) because storage enforces it
  on every write and CAPABILITY-MAP forbids `storage-sqlite` importing the evidence engine: normative
  numbers go where everything may read them, and policy consumes rather than defines them.
- **Witnesses are counted as distinct root originals.** Each supporting source is walked up
  `source_derivation` to the record it was copied, indexed or transcribed from; derivatives collapse
  onto that one record. A source with no recorded lineage counts as its own root — unknown provenance
  is not a hidden duplicate.
- **A T4 user-generated tree can never satisfy the gate by itself** (`SourceTier.can_alone_establish_proof`);
  it enters as `HYPOTHESIS` until a civil, parish or archive source corroborates it.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Keep v3's 85 | Contradicts the same document's GPS criteria; produces "proven" claims with one witness. |
| Store the band as authoritative next to the score | Two fields that can disagree — the defect this replaces, relocated rather than removed. |
| Count *providers* as independent witnesses | MyHeritage and FamilySearch both hosting an image of the same register page would satisfy `PROVEN` with zero corroboration: exactly the error the gate exists to prevent. The graded `independence` component still uses providers, because it measures breadth on a scale while this is a binary safety rule — deliberately computed differently (SPEC §5). |
| Grade conflict severity now | Task 1.3 owns that judgement. Until then **any** unresolved contradiction blocks `PROVEN`, which is stricter than §5 and errs in the safe direction. |

## Consequences

- Fewer claims reach `PROVEN`; more sit at `HIGHLY_LIKELY`. That is the intended outcome, and the
  inspector must always name the failing condition so the gap is actionable rather than mysterious.
- Each score component is persisted with **the weight actually used** plus `policy_version`, so an
  explanation reproduces years later without knowing which region pack was active (SPEC §5).
- Changing a number here means editing SPEC §5 in the same change and superseding this ADR — never
  adjusting a comparison in whichever module happens to be checking.
- M0 ships the gate and its enforcement, not the scoring engine: Tasks 1.1–1.2 produce the score that
  feeds it.
