# ADR-008 — a score carries its explanation and cannot be built inconsistent with it

**Status:** Accepted · **Date:** 2026-10-25 · **Task:** 1.2
**Spec:** §5 (five components, per-component persistence, "show how 97 was reached"), §10 (names the
type `ComponentScores` and imports it from `domain`) · **Code:** `domain/scoring.py`,
`evidence/scoring.py`, `storage/repositories.py` (`ClaimRepository.set_score`)

## Context

SPEC §5 says a confidence score must be explainable: not just 86, but which of the five components
gave it those 86 points, at the weights actually applied. That means an explanation travels with every
score and is persisted beside it (`claim_score_component`).

The first cut of Task 1.2 put that shape in `evidence/scoring.py` as a local result type and had
storage accept `(component, value, weight)` triples plus a policy version. Three things were wrong
with it:

- **Two shapes for one concept.** CAPABILITY-MAP forbids `storage-sqlite` importing the evidence
  engine, so the boundary needed a second representation and every call site needed mapping code —
  the classic start of two definitions drifting apart.
- **Nothing stopped an inconsistent explanation from existing.** A caller could hand storage four of
  five components, a component word that is not in the vocabulary, or parts adding to 71 beside a
  score of 97. Storage-side checks catch only what is written; a score shown on screen and never
  stored, or built while comparing two hypotheses, passed through unexamined.
- **The v3 defect was still reachable.** This project exists because in v3 a conclusion could be
  proven and not-proven at the same time — gradation recorded in one place, evidence in another, with
  nothing forcing them to agree. Storing an explanation that does not sum to its number is the same
  defect wearing different clothes.

## Decision

- **`domain/scoring.py` owns `ComponentScore` and `ComponentScores`.** SPEC §10 already names this
  type and imports it from `domain`; both ends of a score need it and those ends may not meet, so it
  sits below them like `domain/dates.py` and `domain/graph.py` do. Imported by path, per that
  package's convention — not re-exported from the package root.
- **Construction is the check.** A `ComponentScores` cannot exist unless: every component word coerces
  through `ScoreComponent`; each value lies in [0, 1]; each weight is positive; all five components are
  present exactly once when an explanation exists at all; and `total` equals the weighted sum rounded
  **half up**. The band is a derived property, never an argument.
- **The range check is reused, not restated.** Construction calls `ConfidenceBand.from_score`, so the
  0-100 bound stays declared once (SPEC §5's band table).
- **`round_half_up` lives here** and is what scoring uses too: one definition of "nearest integer" for
  every number that can decide a band. Policy keeps its role as numbers-only (ADR-adjacent to Task
  1.1); this is arithmetic, not policy.
- **Storage persists without re-validating.** `set_score(claim_id, score, *, reason, at)` writes the
  claim row and one upsert per component in a single transaction (ADR-003), deriving the band from the
  score. Re-checking over SQL would put one rule in two places with only one able to change.
- **The unexplained case is named.** `ComponentScores.without_explanation(total=…, policy_version=…)`
  exists for scores that arrive without a breakdown — an import carrying somebody else's rating, and
  M0's storage tests. It is spelled out at every call site rather than defaulted, because the screen
  showing such a score can only say "no explanation recorded".

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Validate in the repository (the first cut) | Fires after the caller already holds the object. A score displayed but never stored is unchecked, and the rule ends up living on the one path of several that happens to pass through SQL. |
| A storage-side DTO mirroring the breakdown | Two definitions of the same thing across a boundary that must stay uncrossed, mapping code at each call site, and drift nobody notices until an explanation stops adding up. |
| `total` as a derived property (no field) | Then a score with no components cannot exist at all — which breaks imports carrying a vendor rating, and would have forced M0's gate tests to invent five component rows each just to reach 97, hiding what they test. |
| Accept `band` as an argument | Exactly the v3 defect. Any caller could write `proven` beside 62. |
| Python's built-in `round()` | Banker's rounding: 48.5 → 48 but 95.5 → 96, so a claim one half-point under the gate lands on whichever side the integer below happens to be even. "Why is that one proven?" would have an answer no researcher could reproduce. |
| Keep the result type in `evidence/` and let storage import it | Cheapest diff, and it quietly deletes the module boundary CAPABILITY-MAP draws — after which nothing stops the storage layer depending on scoring policy wholesale. |

## Consequences

- **An inconsistent explanation is unrepresentable**, not merely discouraged: there is no constructor
  that produces one, so tests assert refusals rather than hoping callers validate first.
- **`set_score` takes four arguments** and needed no lint suppression. The repository's argument count
  was the symptom; the missing value object was the cause.
- **A score can be rebuilt from raw text.** `ComponentScore("consistency", …)` coerces, so an
  explanation panel reading stored JSON needs no bespoke parser and still cannot invent a component.
- **What got harder:** an explanation is all five components or none. A future scorer with different
  axes (merge candidates in M3, transcription review in 1.10) needs its own type rather than a partial
  `ComponentScores` — deliberate, since a partial one reads as complete to whatever renders it.
- **`without_explanation` is a known hole**: such a score's total is unchecked against components
  because there are none. It is range-checked, named at call sites, and should be deleted the moment
  nothing produces one.
- **Measured**, not assumed: `domain/scoring.py` 100% branch (12 branches), `evidence/scoring.py` 100%
  (20), `evidence/policy.py` 100% (24); suite at 1081 tests, zero skips; ruff format/check and mypy
  strict clean.
