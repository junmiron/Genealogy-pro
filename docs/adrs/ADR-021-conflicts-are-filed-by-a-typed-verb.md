# ADR-021 — A conflict is filed by a verb the researcher types, not by a write

Status: accepted (Task 1.15, SPEC §4, §5, §6 rule 1, §8, §14 acceptance 5).

Code: `src/genealogy_pro/evidence/conflict_scan.py` (compare), `src/genealogy_pro/app/conflict_view.py`
(read and file), `src/genealogy_pro/app/conflict_commands.py` (`gpro conflicts`),
`src/genealogy_pro/app/routes/conflicts.py` (`/api/conflicts`, `/api/conflicts/scan`).

## Context

SPEC §5 makes an unresolved contradiction the reason a conclusion cannot be `PROVEN`, and §14
acceptance 5 asks for a view of contradictions with both sides. The rows already exist — the
`contradiction` table, `ContradictionRepository.record`, and the severity derivation of ADR-009.
What was missing is *how a disagreement gets into that table*.

Three ways to get there:

1. **Detect at every claim write.** `ClaimRepository.create` compares the new claim against the
   live ones and files what it finds. Rejected. A claim is often entered in pieces: a date first,
   the place later. Comparing at write time files a conflict against a record that is not finished,
   and SPEC §6 rule 1 says the system proposes, never decides — an automatic filing is the
   system deciding that two of the researcher's own statements are incompatible before the
   researcher has looked. It also puts a comparison engine on the hot write path for a question
   nobody asked yet.
2. **Detect only when the gate is evaluated.** The gate already refuses `PROVEN` when a
   contradiction exists, so detection would ride on `gpro chain`. Rejected: a `HYPOTHESIS` never
   reaches the gate, and the researcher who wants to know *where their records disagree* is exactly
   the one not yet trying to prove anything. Detection would then be a side effect of a read that
   writes — the same pattern §5 forbids.
3. **An explicit sweep the researcher runs.** Chosen.

## Decision

`gpro conflicts scan` (and `POST /api/conflicts/scan`) is the only thing that files a swept
conflict. `evidence/conflict_scan.find_conflicts` compares statements and decides nothing about
the corpus; `app/conflict_view.scan_conflicts` is the only caller that writes, and it writes
through `ContradictionRepository.record`, the same guarded path a researcher uses to file a
disagreement by hand.

Exactly six fields are swept — `birth_date`, `birth_place`, `death_date`, `death_place`, `mother`,
`father` — because a person has one of each. Marriage, residence, occupation and name variants are
out: a person can marry twice and live in three villages, and sweeping those would file
disagreements the corpus does not contain. Anything else a researcher does find is filed by hand,
and the view shows it.

One `load_conflicts` sits behind the CLI, the API and the browser panel. Severity and the
explanation come from `contradictions.compare_assertions` (ADR-009); the surfaces only render the
text the view already produced.

Running the sweep twice files nothing new. Two guards cover two different repeats:
`_already_filed` matches the conclusion *pair*, so a scan cannot reopen a disagreement somebody
already adjudicated; `record`'s own guard matches the two *texts*, so three claims naming two
different mothers file one conflict, not three. The report counts `filed` and `already_on_file`
separately, because "2 conflicts" printed while nothing was written is a false statement about the
corpus.

## Consequences

- Detection is auditable: every swept conflict carries `reason="found by \`gpro conflicts scan\`
  (<comparison>)"`, so a chain shows who filed it and why.
- A corpus can contain an unfiled disagreement. That is the price of option 3, and it is the right
  price: the researcher chooses when their records are complete enough to be compared.
- The sweep is a write, so it needs a database and is refused on a read-only or missing one with a
  plain sentence rather than a traceback.
- The whole sweep is one transaction. Filing 200 conflicts in 200 transactions measured **9.8 s**;
  in one transaction it is **56 ms**, and a sweep that dies in the middle leaves nothing filed at
  all, so the counts it prints always match the rows on disk (SPEC §12). A sweep called inside
  somebody else's transaction joins it instead of ending it.
- Adding a seventh swept field means adding a comparison kind, not a branch in three surfaces.
