# ADR-010 — validation findings are additive to the gate, and advice is not adjudication

**Status:** Accepted · **Date:** 2026-10-25 · **Tasks:** 1.3
**Spec:** §5 (tree sources "can never by itself satisfy `PROVEN`"; citation quality governs over tier;
an assertion cannot promote a user-generated source), §4 (both sides persist), §12 (ask before adding a
gate condition) · **Code:** `evidence/validation.py`, `evidence/scoring.py` (`record_strength`)

## Context

Two rules in SPEC §5 existed as text and as tested properties, and were enforced nowhere.

The first is the tree rule: a conclusion resting only on T4 web trees or T5 recollection can never be
`PROVEN`. `SourceTier.can_alone_establish_proof` states it and has been unit-tested since Task 0.2 — but
**nothing in `src/` ever read that property**. Under the ratified weights nothing looks wrong either: an
all-tree claim caps at **78**, far below 95, so the outcome is correct by arithmetic coincidence. That is
precisely how an unenforced rule survives review — it produces no symptom until a pack re-weights
`source_quality`, at which point hearsay starts scoring as proof and the one sentence §5 wrote to stop
that has no code behind it.

The second is what Task 1.3 asks for: "resolution recommendations preserving alternatives". A recommender
needs some notion of *which document is stronger*, and there are two ways to get one — reuse scoring's, or
write a small local ranking. The second is quicker and creates a second definition of strength beside the
first. The same task also risks a quieter confusion: an object that says "side 2 looks better" is one
type-compatibility accident away from being the adjudication itself, in a project whose whole premise
(ADR-002) is that competing alternatives coexist until a researcher settles them.

## Decision

- **`evidence/validation.py` holds rules that are neither arithmetic nor thresholds**, because those two
  already have homes (`scoring.py`, `policy.py`) and a rule with no home gets bolted onto whichever module
  was open last.
- **Findings are additive to the gate, never a replacement for it.** `ClaimRepository.proof_check()`
  (ADR-004) remains the write-time authority on whether a claim may be `PROVEN`. Nothing in this module
  recomputes that: two places making the same call is how they begin to disagree.
- **Findings and gaps divide the labour, and the line is drawn at *present* versus *absent*.**
  `ComponentScores.gaps` says what an evidence set is missing — soft, costs points, already covers undated
  and untyped records. A `Finding` says a SPEC rule is being **broken by what is actually there**. A claim
  can have both, neither, or one without the other; conflating them would either hide violations inside a
  point total or price a rule that §5 states categorically.
- **Findings are derived on demand and never persisted.** `claim.status` and `claim.band` are what storage
  records, so renaming a `FindingCode` costs no migration and cannot contradict a row written under an
  older name — the failure mode SPEC §4 was written against.
- **The tree rule is a finding rather than a gate condition or a scoring penalty.** It clears the moment one
  authority-issued record appears among nine web trees, which is what makes it categorical about
  *composition* rather than continuous about quantity: a penalty would tax every mixed claim, and a sixth
  gate condition needs §12 approval. The residual gap this leaves is recorded below and put to the user as
  D-2.
- **Ranking uses scoring's own yardstick.** `evidence/scoring.py::_record_value` became public
  `record_strength(record, policy=DEFAULT_POLICY)` so a recommendation cannot rank on a different scale than
  the score it will feed. One formula for "what is this document worth as evidence", one place to change it.
- **A recommendation decides nothing.** Ties and missing documents answer `preferred_side=None` with a
  rationale naming what would settle it, and the return type is deliberately *not*
  `domain.entities.ContradictionResolution`, so handing advice to `ContradictionRepository.resolve()` is a
  mistake a reader can see rather than one a program makes silently.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Enforce the tree rule as a sixth condition in `proof_check()` | §12 ask-first, and it answers a different question: the gate asks whether this conclusion may be written; the rule asks whether the evidence set could ever establish anything. Deferred to the user rather than folded into a commit (D-2 below). |
| Penalise tree-only support in `source_quality` | Turns a categorical sentence ("can never by itself") into a number nobody ratified, and charges mixed evidence sets for the trees beside them — one certificate would not clear it, which contradicts §5's own wording. |
| Keep `_record_value` private and write a small tier ranking in `validation.py` | Two scales for "which document is stronger" on opposite sides of a module boundary: advice could favour the side `source_quality` then ranks lower. That is v3's four-definitions-of-`PROVEN` defect at a smaller scale, and no test would notice until it mattered. |
| Break ties by recency, provider count, or "most complete record" | Every one of those is an unratified threshold smuggled in through the back door of a helpful default — and in the specific case that matters (competing parentage) it would silently resolve what ADR-002 says must coexist. |
| Return `ContradictionResolution` from `recommend_resolution()` | Advice becomes adjudication by type-compatibility: the reviewer's click and the program's guess turn interchangeable, and §4's "both sides persist" starts depending on nobody passing the wrong object. |
| Persist findings so history can be replayed from them | A stored explanation that outlives its evidence is exactly the row/band divergence this project keeps removing; scores are already in `provenance_log`, and findings recompute from what the claim rests on now. |

## Consequences

- **Nothing calls `claim_findings()` yet.** Task 1.7 (manual capture), Task 1.12 (review queue) and
  Task 1.14 (provenance inspector) are where it reaches a researcher. Until then the tree rule can fail
  only in tests — stated plainly, because "the rule is implemented" and "the rule bites anywhere" are not
  the same claim, and this project's defect class has always been the gap between them.
- **Residual gap, put to the user as D-2:** with no write-time enforcement, a pack that overrode
  `source_quality` could let T4/T5 evidence reach 95 with no authority-issued record anywhere in the set.
  Recommended fix is `min_authority_backed_sources = 1` in `domain/enums.PROOF_GATE` plus a named failure in
  `proof_check()` — no observable change under the ratified weights, which is also why it cannot be caught
  by testing behaviour alone. It adds a gate condition, so §12 requires approval; not applied here.
- **`record_strength` is now public surface of `evidence/scoring.py`.** Changing its scale changes
  recommendations too — deliberate coupling, and the reason both must never have separate formulas.
- **Recommendations inherit §5 rather than restating it**, so they inherit its precedence silently: an
  asserted `QUALITY_OF_DATA` beats a better tier, and cannot promote a tree or an oral account. Two tests
  pin exactly that (a T3 cited at QUAY 3 outranks a T2; typing "3" into a web-tree citation does not make it
  primary) because inheritance is invisible until someone re-implements the ranking locally.
- **Emphasis cannot change which document is stronger.** `with_weights()` moves what a claim *scores*; a
  test pins that a pack de-emphasising `source_quality` still gets the same recommendation, so advice about
  evidence does not drift with how much a region pack cares about the answer.
