# ADR-011 — competing parents are detected by recorded position, never settled by projection

**Status:** Accepted (interpretation flagged for user ratification) · **Date:** 2026-10-25 · **Tasks:** 1.4
**Spec:** §4 ("Derived tree projection" -- "never silently pick one"), §5 (bands; fail-closed on unknown),
§12 (never delete, never invent) · **Code:** `evidence/projection.py`, `domain/enums.py` (`ParentSlot`)

## Context

SPEC §4 says the displayed tree is a pure function of claims: an edge exists when a claim for that pair is
strong enough, its confidence is the max over those claims, and "where two *different* parents are both
`PROVEN` for the same child, mark `unresolved_conflict` and render **both** with a warning badge -- never
silently pick one".

Implemented literally, that sentence flags every well-documented child in the database. A child with a
recorded mother and a recorded father *is* "two different parents both proven" -- so the rule as written
describes normal genealogy, not a defect. And a warning badge shown on every family is a badge nobody
reads: alert fatigue is how real contradictions get skipped, which would undo the point of having them.

The reason §4 can be read that way is that the schema has no place to put what the rule actually means.
`claim_role.role` records `parent`, never `mother`/`father` (Task 0.8 kept it free TEXT so marriage,
witness and godparent roles cost no migration), so two parent rows for one child are indistinguishable as
"competing candidates" or "one of each" from the role edges alone.

Three smaller decisions sit on the same path, each with a silent-failure alternative: what happens to an
edge whose claims were never scored; whether parents are listed by strength (a ranking reads as a choice);
and whether a rejected conclusion still draws a line because its number was high.

## Decision

- **Projection reports, it does not choose.** `project_parent_sets()` is pure over the rows a
  `GraphStore` walk returned: no SQL, no clock, no locale formatting -- so a tree can be rebuilt from
  stored claims years later and comes out identical, including under claim-order permutation (the task's
  acceptance criterion, tested as a Hypothesis property over drawn permutations).
- **A conflict is two or more candidates in the same recorded position** (`domain.enums.ParentSlot`:
  `father`, `mother`, `unknown`). Positions come from what the record said, and mapping sex onto a slot
  belongs to whoever read the record -- not to projection, which would otherwise be guessing at vocabulary
  it does not own.
- **More than two distinct parents for one child is a conflict whatever their sexes**, because that is the
  most a person can have; this catches competition that missing metadata hides.
- **Candidates with no recorded sex are left unplaced**: visible, unflagged, with the ambiguity named in
  `ProjectedParentSet.caveat`. They are not silently grouped into "the other parent" (wrong for rivals) and
  not silently treated as rivals (would flag every family where a register omitted sex). Neither guess is
  made; the open question is written down instead.
- **Parents are ordered by person id, never by score.** A list sorted by strength picks a winner
  presentationally while claiming to show alternatives -- exactly what §4 forbids, done with typography
  instead of logic.
- **Unknown strength cannot draw an edge.** A pair whose claims carry no score is reported in
  `TreeProjection.unshown` as `UNSCORED`, even when the caller lowers `min_band` to `speculative`: a claim
  nobody has scored has not failed the floor, it has never met it (§5's fail-closed rule).
- **Below the floor is reported, not omitted.** Links weaker than §4's floor come back as `UnshownLink`
  rows with their score, band and claims -- "too weak" is a finding a researcher can act on; an absence is
  not. The default floor is §4's own words (`highly_likely`), read through
  `ConfidenceBand.lower_bound`, so no boundary exists in this module.
- **A rejected conclusion draws nothing**, however high it scored, and its claims stay out of the edge's
  `claim_ids`. A child whose every link was rejected appears nowhere: "nothing stands" is a different
  answer from "no parents", and only the claim list can tell them apart (Task 1.14).

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Implement §4 literally -- any two proven parents for one child is `unresolved_conflict` | Flags every complete family. The badge stops being read, so real conflicts lose their signal; the rule's purpose defeats its own text. |
| Pick the highest-scoring parent and draw one edge | "Never silently pick one" named as forbidden in §4 itself. It would also make a tree change shape whenever any claim is re-scored. |
| Infer position from surname or given name (Galician patronymics, `-ez`/`-a` endings) | Invents facts about people in the one structure whose job is to show alternatives (§12). It would be wrong often enough to hide real rivalries and manufacture false ones. |
| Group unknown-sex candidates together as rivals | Manufactures conflict out of missing metadata: most parish children in this corpus have two parents recorded with sex on neither, and every one becomes a "contradiction". |
| Order candidates by score so the best appears first | A ranking is a choice expressed in layout; reviewers read top-of-list as "the answer" regardless of badges. |
| Treat an unscored claim as `speculative` (band from 0) and let it draw at low floors | Turns "nobody has computed this" into "this was computed and came out weak", and lets an unexamined conclusion draw a line in somebody's tree. |
| Drop weak links silently rather than returning them | The M1 headline is a coverage-gap report; the gaps are the product. An omitted link cannot be listed, counted or fixed. |

## Consequences

- **`ParentSlot` is new domain vocabulary** with no production writer yet. Nothing maps `person.sex` to it
  until Task 1.5 (GEDCOM import) and Task 1.7 (manual capture), so today every candidate arrives unplaced
  unless a caller supplies slots -- meaning real conflicts are *under-reported* rather than over-reported,
  which is the safe direction but must not be mistaken for the feature working end to end.
- **A mapping helper deliberately does not exist yet.** Deciding that `"F"`, `"femelle"`, `"muller"` and
  `"Female"` all mean mother is record-vocabulary work (SPEC §7 puts language in packs, Task 1.8); writing
  an Iberian-only guess into `domain/` would be the same mistake as inferring sex from a name.
- **The interpretation of §4 needs ratification.** ADR numbering is load-bearing and SPEC §5 cites ADRs by
  number, so this record does not edit SPEC: if the user prefers the literal reading, or wants slots stored
  on `claim_role` rather than derived from person sex, that is a schema/policy conversation (§12 ask-first),
  raised as an open question in `tasks/todo.md`.
- **Determinism is now a tested property of the tree**, not an aspiration: drawn permutations of up to six
  claim rows over two children and four candidates must project identically, which pins first-wins merges
  and arrival-order notes at once.
- **Layout still belongs elsewhere.** `LineageEdge.depth` is ignored here because generation distance only
  means something relative to the root a walk started from; Task 1.13 computes it when it renders.
