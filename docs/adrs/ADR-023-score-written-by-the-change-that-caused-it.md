# ADR-023 — A score is written by the path that changed the evidence

Status: accepted (Task 1.12/1.17, SPEC §5, §6 rule 5, §13, §14 acceptance 3).

Code: `src/genealogy_pro/evidence/rescoring.py` (the seam), called from
`capture/evidence.py`, `review/queue.py`, `gedcom/importer.py`, `app/conflict_view.py`;
`domain/scoring.py` holds the arithmetic, `storage/repositories.py` holds the write.

## Context

`score_claim()` (pure arithmetic) and `ClaimRepository.set_score()` (the write) have existed since
Task 1.2, each tested alone. Nothing joined them. Every conclusion an import or a handwritten note
created landed in `claim` with `score IS NULL`: the tree had no band to draw, the chain had no
arithmetic to show, and `PROVEN` — 95 plus the gate — was unreachable in a real database no matter
how well the person was documented. SPEC §14 acceptance 3 says the tree must render bands; a NULL
score renders nothing.

The join has three plausible shapes, and they differ in what happens when evidence changes.

## Decision

**One seam, called by the write paths.** `evidence/rescoring.py` is the only place rows become a
score. `rescore_claim` reads a claim's live supports and its contradictions, runs the closed form,
and hands the result to the repository, which writes score, band and the five component rows in one
transaction (ADR-008). Capture, review acceptance, GEDCOM import and conflict filing all call it.

**Re-scoring an unchanged claim writes nothing.** `_already_scored` compares the stored total, the
stored band, the stored policy version and all five component rows; if every one matches, no write
happens. A re-import that changes no evidence is a no-op (SPEC §6 rule 6), and the audit trail is
supposed to record changes.

**A policy change re-scores everything.** `rescore_live_claims` exists for SPEC §6 rule 5: pass a
different `ConfidencePolicy` and every live claim gets recomputed. Retired claims are never in that
set — `ClaimRepository.get` refuses a tombstoned row, so a set-aside conclusion has no band to draw.

**An unreadable date is unknown, not zero.** `_years_since_event` returns `None` when either side
fails to anchor, and `ConfidencePolicy.proximity_value` scores unknown separately from distance
zero. A register written in a month spelling the vocabulary cannot read is not a record written on
the day of the event.

## Alternatives considered

- **Score at read time.** The chain and the tree could compute the number each time they render.
  Rejected: SPEC §13 budgets a deterministic read, and re-running the arithmetic on every render
  spends that budget on work the database already did. It also makes "what did the tree say last
  week" unanswerable — the number would drift with the policy without a row recording it.
- **Score inside `ClaimRepository.set_score`.** Rejected: the repository has the claim, not the
  contradiction picture or the region vocabulary. Putting the join there either widens the
  repository's reach across layers the CAPABILITY-MAP boundary forbids, or forces callers to hand it
  data it cannot verify.
- **Score only at import and capture, never again.** Rejected: a conflict filed after the fact
  changes consistency, and SPEC §5's band is a property of the current evidence set, not the
  evidence set at creation.
- **Write on every recompute, no comparison.** Rejected: it is the cheapest way to fill the
  provenance log with entries that correspond to no change, which makes the audit trail a measure of
  how often the tool ran rather than what the researcher did.

## Consequences

- The number on screen is the number the evidence produces now, and the chain can show the five
  components because they are stored beside it.
- "Did this score change?" is a query, not a diff of conversations: unchanged re-scoring leaves the
  provenance count identical, verified against a real database.
- A write path that forgets the seam produces a NULL score, which is the failure mode this ADR
  exists to prevent; the acceptance runner counts unscored live claims and reports it (0 unscored
  across 69 claims on the real fixture).
- Scoring is measured, not assumed: 100,000 claims score at p95 0.0103 ms, inside SPEC §13's
  10 ms per claim.
