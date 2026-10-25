# ADR-009 — severity comes from the comparison, and an undecidable pair is not a conflict

**Status:** Accepted · **Date:** 2026-10-25 (migration and severity rule approved by the user before
writing) · **Tasks:** 1.3
**Spec:** §4 ("Both sides persist"), §5 (`consistency`, gate `unresolved_major_conflicts = 0`), §12
(never delete contradictions) · **Code:** `storage/migrations/0005_contradiction_severity.sql`,
`domain/enums.py` (`ConflictSeverity`, `ResolutionOutcome`), `domain/entities.py`
(`ContradictionSide`, `ContradictionResolution`), `evidence/contradictions.py`,
`storage/repositories.py` (`ContradictionRepository`)

## Context

SPEC §5 spends 15 of 100 points on `consistency` and blocks `PROVEN` on unresolved **major** conflicts.
Neither was reachable: no repository, no `INSERT INTO contradiction` anywhere in `src/` or `tests/`. So
every claim scored "no conflicting evidence" (1.0), collected those 15 points for free, and the gate's
`unresolved_major_conflicts = 0` passed by counting an empty table. A conclusion could be labelled
`PROVEN` with a contradiction sitting on it — v3's defect class, in the one place SPEC §4 says
conflicting evidence is *allowed by design*.

Making conflicts writable is the easy half. The hard half is that **SPEC §5 names "major" and "minor"
but never says what separates them.** If a researcher picks the word, then whether a conclusion can be
called proven depends on how strongly somebody felt about a difference of opinion — which is v3's four
definitions of `PROVEN` arriving by another door. A policy number cannot fix this either: no threshold
distinguishes "competing parentage" from "the same village spelled twice".

## Decision

- **Severity is derived from the comparison that found the difference**, never typed
  (`evidence/contradictions.py::classify_severity`):

  | Comparison result | Severity recorded | Consistency cost (§5) |
  |---|---|---|
  | `CONFLICTING` | `major` | 0.0, blocks `PROVEN` |
  | `CONSISTENT`, written differently (coarser place that contains the finer one, alternate spelling) | `minor` | 0.4, does not block |
  | `CONSISTENT`, same canonical text | nothing recorded | — |
  | `INDETERMINATE` | **nothing recorded** | — |

- **`INDETERMINATE` produces no conflict at all.** "About 1884" against "12 MAR 1884" cannot be decided,
  because an approximate qualifier has no extent to compare (Task 0.3's deliberate choice). That is a
  gap — something to look for — not a disagreement to adjudicate. It is reported as a gap by scoring,
  which already lists what is missing from an evidence set.
- **Both alternatives become rows** (`contradiction_side`, keyed by side number) so a conflict can be
  compared, re-scored and attributed to a winner. Prose in `explanation` remains, for the reader.
- **An outcome vocabulary with two members only**: `resolved_in_favour`, `reconciled`; `NULL` means still
  open. There is no "dropped it" member, because closing conflicts by declaring them settled must not be
  expressible. Cross-column rules live in SQL CHECKs *and* entity construction — SQL has to hold for a
  restored archive that never runs Python construction.
- **The gate now blocks on majors only**, as SPEC §5 states. Task 0.7 had blocked on any unresolved
  conflict as a deliberately stricter placeholder while severity did not exist; keeping it would make a
  spelling variant and competing parentage indistinguishable in the one place that has to prioritise
  between them.
- **Under the default weights that relaxation is invisible, and that is worth saying out loud.** An open
  minor scores `consistency` at 0.4 = 6 of 15 points, so the best total any claim with one can reach is
  **91** — below the 95 `proven` needs:

  | Consistency state | Value | Best possible total | Can reach `PROVEN`? |
  |---|---|---|---|
  | no conflicting evidence | 1.0 | 100 | yes |
  | resolved in this claim's favour | 0.7 | 96 | yes |
  | unresolved minor | 0.4 | **91** | no — by arithmetic, not by gate |
  | unresolved major | 0.0 | 85 | no |

  So the gate change matters in two places rather than none: weights are pack-overridable (SPEC §5), and
  a pack that de-emphasises `consistency` would otherwise let an open minor through unnoticed; and the
  review queue needs the distinction to prioritise, which is its real purpose. The score is what does the
  blocking today.
- **Zero new policy numbers.** The mapping reuses §5's four existing values; nothing in
  `evidence/policy.py` moved.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| The researcher types the severity when filing a conflict | Makes "proven" rest on the recorder's confidence in their own judgement — the defect this project exists to remove, relocated from thresholds to adjectives. |
| `INDETERMINATE` counts as a (minor) conflict | Every approximate date in a Galician register blocks proof on its own claim forever, and the rational response is to delete contradictions — which §12 forbids. Design that punishes honesty gets worked around. |
| `INDETERMINATE` counts as agreement | Missing information raises a score: fail open, and invisible. |
| A third severity ("unknown") with its own consistency value | A new policy number nobody ratified, reachable only by pairs nothing can decide — i.e. it pays points for not looking. |
| Keep blocking on any unresolved conflict (Task 0.7's placeholder) | Stricter than SPEC and blind: the review queue cannot tell a fatal conflict from a clerical one, so everything is equally urgent and nothing gets resolved. |
| Keep both sides as prose in `explanation` | §4 says both sides *persist*. Prose can be read but not compared, ranked, re-scored or attributed to a winner — so "resolved in this claim's favour" (0.7) has no referent. |
| Add severity as a plain column with no default and backfill nothing | `NULL` would need a rule at every read; `DEFAULT 'major'` fails closed if a row ever appears without one, and the table holds zero rows today so nothing is regraded. |

## Consequences

- **The 15 points become real.** Claims that collected them for free lose them as soon as anything
  writes a conflict — which is Task 1.5 (import compares records) and Task 1.7 (manual capture). Until
  then the component still reads "no conflict", but now because nothing has been compared rather than
  because comparison was impossible. Worth stating plainly in M1's coverage-gap framing.
- **Detection re-runs**, so filing needs a duplicate guard: `DuplicateContradictionError` when an open
  conflict on the same subject and field already holds these two assertion texts (order-insensitive).
  Refusing loudly rather than inserting a second row is what keeps the review queue worth reading; the
  same pair can be filed again once resolved, because new evidence re-opening a settled question is a
  finding, not a bug.
- **`resolve()` requires a non-blank reason** — the only write in this repository that insists on one,
  because it is the only one that buys points (0.7 of `consistency`). Judgement call made while building,
  not separately ratified.
- **Open question found and *not* silently fixed: what does a conflict resolved *against* a claim cost
  it?** SPEC §5's four states do not name that case, so today the losing conclusion reads "no
  conflicting evidence" (1.0) and passes `unresolved_major_conflicts = 0`. Verified by probe: after
  adjudicating between two competing birth claims in favour of one, the loser's counts drop to
  `open_major=0, resolved_in_favour=False` — an argument it lost leaves its consistency perfect. Fixing
  this needs either a fifth consistency value or a new gate condition, both SPEC §12 ask-first changes,
  so it is surfaced rather than invented (see the Task 1.3 entry in `tasks/todo.md`).
- **Storage reports what it cannot yet price**: `ConflictCounts` carries the numbers; the app layer maps
  them to `evidence.scoring.Conflicts`, per ADR-008's boundary rule — storage still does not import the
  evidence engine.
