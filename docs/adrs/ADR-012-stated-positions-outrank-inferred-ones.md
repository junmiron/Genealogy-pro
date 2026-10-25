# ADR-012 — stated positions outrank inferred ones

**Status:** Accepted (ratified by user delegation, 2026-10-25) · **Date:** 2026-10-25 · **Tasks:** slice
between 1.4 and 1.5 (prerequisite to the GEDCOM importer)
**Spec:** §4 ("Derived tree projection" -- "never silently pick one"), §7 (record vocabulary),
§12 (never delete, never invent) · **Code:** `domain/enums.py` (`LineageRole`), `domain/graph.py`
(`LineageEdge.role`), `storage/graph_store_sqlite.py`, `evidence/projection.py`

## Context

ADR-011 implemented §4's conflict rule with slots derived from recorded sex alone, because at the time
nothing wrote `mother`/`father` into `claim_role`: "the position had to come from somewhere else", and
sex was the only somewhere. That reading was flagged for ratification as open question D-3 in
`tasks/todo.md`, with the alternative named: store slots on `claim_role` at import time, making position
a recorded fact rather than a derived one.

The GEDCOM importer (Task 1.5) made the question urgent. A family record names its husband and wife
explicitly (`HUSB`/`WIFE`) -- the real MyHeritage export carries FAM records with both (see
[docs/myheritage-export-profile.md](../myheritage-export-profile.md)) -- and a position stated by a
record is more specific than anything projection could infer. If the importer had to discard it, two
competing mothers would become indistinguishable from one mother and one father: exactly the case §4's
conflict rule exists for, lost at the door where data enters. Discarding what a record stated is the
silent data loss this project exists to prevent; inventing slots from sex instead is what §12 forbids.

A second case sits on the same path and has no clean answer by construction: corrupted data can name one
person *both* mother and father of the same child (two records disagreeing). Whatever projection does
there, it must not do silently.

## Decision

- **Stated positions are vocabulary.** `LineageRole` gains `MOTHER`/`FATHER` beside `CHILD`/`PARENT`.
  They are stated positions on one parent-child relationship, not a second kind of parenthood: traversal,
  scoring and projection all keep treating the link as one claim. `claim_role.role` stays free TEXT -- no
  migration, because a CHECK would make every future role (marriage, witness, godparent) a schema change.
- **Traversal accepts every stated position at the parent end**, in both directions (`_PARENT_ROLES`), and
  `LineageEdge` carries what was stated on the parent end as a required field. There is no default because
  "unstated" has its own word: `parent`. Projection never re-guesses a position the source already gave.
- **Slot resolution is two-source with precedence** (`evidence/projection.py`, `_slot_of`): first, a claim
  that named its parent `mother` or `father` settles the slot without consulting anything else; second, a
  plain `parent` edge falls back to the person's recorded sex as mapped by whoever read the record (the
  caller-supplied `slots`, whose role is now explicitly *fallback*). Absent both: `UNKNOWN` -- never
  inferred from a surname or given name.
- **A candidate named in both positions by different records is placed nowhere and flagged on that edge
  alone**, with a reason naming the disagreement; recorded sex does not break the tie, because choosing one
  side would be exactly the silent pick §4 forbids. The flag comes first in the fixed reason order: it is a
  defect of the evidence naming this candidate, before any comparison with other candidates.
- **Stated slots join rivalry with inferred ones.** A record that named one candidate mother competes with
  another whose motherhood was only inferred from sex -- they occupy the same position whatever its source.

## Alternatives considered

| Option | Why it was rejected |
|---|---|
| Discard `HUSB`/`WIFE` at import and keep plain `parent` edges | Silent loss of exactly the information §4's conflict rule needs; two competing mothers become indistinguishable from one of each. The importer would record less than the record said, which is a lie by omission. |
| Store slots in a new column or table instead of role vocabulary | A second place for the same fact: the role edge already says who holds which position. It would also cost a migration nobody asked for (§12) and duplicate `claim_role`'s meaning on every row. |
| Let recorded sex override stated roles | Inverts what "stated" means. The register that named someone mother is more specific than the person file's sex field; letting the weaker source win re-creates ADR-011's ambiguity in the opposite direction, and would flag or misplace families whose records are simply consistent but differently worded. |
| Resolve a both-positions-stated candidate by recorded sex | The one case where guessing produces a confident wrong answer: two records disagree about who this person is to the child, and picking a side is §4's forbidden silent pick. Flag it, place nothing. |
| Make `mother_of`/`father_of` separate claim types | A second kind of parenthood would fork traversal, scoring and projection for what is one relationship with an attribute. Positions are attributes of parent-child claims; the role-edge pattern (ADR-002) already carries them. |

## Consequences

- **`LineageEdge.role` is required**, so every construction site states what the record said. Only
  traversal constructs edges in production; one test helper needed updating, and the Hypothesis strategy now
  draws roles from the three parent-side values, which makes the permutation property cover mixed-role
  merges (including a pair stated both ways) for free.
- **The projection's `slots` argument is now a fallback.** Callers passing sex mappings behave exactly as in
  Task 1.4 wherever records stated no position, so nothing that worked before changes shape; the new
  behaviour only appears where a record actually named a position.
- **Conflicts are now detectable from the record alone.** Two stated mothers conflict even when both
  persons' sexes were never recorded -- closing ADR-011's "real conflicts are under-reported" gap for the
  HUSB/WIFE case, which is what real exports carry. The caveat wording still says "no recorded sex", because
  after excluding already-flagged candidates it names exactly that set.
- **Deliberately not done:** a record naming someone mother while their person file's sex is male places
  them by the stated role without flagging the mismatch. Surfacing that disagreement belongs to the
  contradiction work (Task 1.15 / review queue), which compares claims with evidence; projection reports
  positions, it does not audit records against each other. Recorded here so nobody later calls it an
  oversight or "fixes" it by inventing a severity for display-layer findings.
- **The importer is unblocked.** Task 1.5 can write `mother`/`father` role rows from `HUSB`/`WIFE` without
  losing information, and `_UID` re-imports keep them idempotent because the position travels with the claim
  rather than being recomputed.
