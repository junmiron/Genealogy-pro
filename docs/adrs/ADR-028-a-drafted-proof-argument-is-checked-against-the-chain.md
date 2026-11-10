# ADR-028 — A drafted proof argument is checked against the chain, and refused whole

Status: accepted (Task 1.21, SPEC §5, §6 rules 2 and 4). Ratified 2026-11-10.

Code: `src/genealogy_pro/ai/narrative.py`, `src/genealogy_pro/app/draft_commands.py`,
`tests/unit/ai/test_narrative.py`, `tests/integration/test_ai_draft_cli.py`.

## Context

SPEC §1 story 6 promises a GPS-style proof argument, and SPEC §6 lists narrative drafting as an AI
capability under one condition: prose "from a deterministic evidence package only". Rule 2 adds the
hard part — any generated text referencing a record must cite identifiers supplied in its input, and
a validator rejects output containing person/place/date tokens absent from the package. SPEC §5 adds
a second, sharper part: the gate decides `PROVEN`, the model never does.

A proof argument is the most dangerous AI output in this project because its failure mode is fluent.
A transcription that garbles a name is visibly wrong. A paragraph that reads like a published
argument and calls a `possible` conclusion `proven` is not visibly wrong, and a researcher who has
already trusted the chain view will read it as the conclusion itself. The existing guard in
`ai/extraction.py` checks quoted values against the text the model was shown; drafting produces prose,
not quoted values, so it needs the same containment applied to identifiers and years, plus a verdict
check no extraction guard has to make.

## Decision

`ai/narrative.py` builds a `DraftPackage` from `app.chain_view.load_chain` — the same deterministic
read the CLI and the API use — and orders its legs by SPEC §5's priority: the claim line, then
witnesses tier-first and within a tier by confidence, then filed conflicts, then the component
arithmetic, then the gaps, then the transcription segments. The package is truncated to the loaded
model's window (`drafting_budget`, capped at `MAX_DRAFT_RESERVE = 4096`), and the legs that fell out
are kept in `package.omitted` and printed in the draft's header rather than silently dropped.

`guard_draft(package, draft)` then refuses the draft outright when it cites an identifier or a year
that is not in the package, or when it asserts proof the gate denied. The assertion check is not a
bare word search: negated and qualified uses ("not proven", "needs proven") are removed before the
search, so a draft that quotes the chain's own wording is not refused for saying the thing the chain
said. `_PROOF_ASSERTION` requires a copula or a verb of proving — "is proven", "has been proved",
"proves that", "conclusive", "beyond reasonable doubt".

The draft is never written to the database. `handle_ai_draft` opens the database through
`ai/guard.py`'s read-only connection, so the command structurally cannot write, and the verdict line
in the header comes from the chain, not from the model.

## Alternatives considered

- **Repair the draft instead of refusing it** — strip the invented citation and print the rest.
  Rejected: a partial argument is still an argument, and the reader cannot tell which sentences
  survived surgery. Rule 2 says a validator "rejects output containing" such tokens; rejection is the
  specified behaviour, and a refused draft with the offending tokens named is a more useful output
  than a silently edited one.
- **Let the model write the verdict line too** — ask it to summarise whether the claim is proven.
  Rejected outright by SPEC §5. The header prints the gate's sentence, and the guard refuses any
  draft that contradicts it.
- **Write the draft as `proposed_evidence`** — rule 1's landing place for model output.
  Rejected: rule 1 governs machine claims about *evidence*. A draft is prose about a conclusion that
  already exists. Making it a research row would create a second, unreviewed place where a
  conclusion lives.
- **Build the package from a fresh SQL query rather than `load_chain`** — cheaper, and the drafting
  code would not depend on the chain view. Rejected: two readings of the same chain diverge, and a
  draft argued from a reading the researcher never saw is exactly the drift ADR-019 was written to
  prevent.
- **Skip the year check** — years are not identifiers, and a draft mentioning 1812 when the package
  says 1812 is fine. Rejected: the year is the citation in genealogical prose. `_YEAR` is checked
  against the same containment the extraction guard uses, so a date the model pulled from its own
  knowledge of the period is caught the same way a fabricated record id is.

## Consequences

- A draft that fails the guard produces exit 4 and names the offending tokens. The researcher sees
  what the model invented rather than a cleaned-up version of it.
- The token estimate is `len(text) // 4`, the same rule of thumb the model servers use. A real
  tokenizer would need SPEC §12's dependency approval; the estimate only decides what to drop, and
  the server's own usage counts are reported in the footer when the server provides them.
- `_IDENTIFIER` is case-insensitive. A model that capitalises a uuid names the same kind of
  identifier, and a guard that only matched the case the database stores would be checking
  formatting rather than citations.
- Harder: the guard is a word check on prose, not a reading of it. `_PROOF_ASSERTION` covers the
  forms an overstated draft actually takes — "is proven", "has been proved", "proves that",
  "conclusive", "definitive", "settled fact", "beyond reasonable doubt" — but a sentence like "no
  researcher would dispute this" is a claim of certainty the pattern cannot see. The verdict header
  sits directly above the prose, so the disagreement is still on the page.
