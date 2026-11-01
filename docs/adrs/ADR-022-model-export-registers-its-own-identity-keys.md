# ADR-022 — An export is written from the database, and it registers its own identity keys

Status: accepted (Task 1.16, SPEC §6 rule 6, §8, §12, §14 acceptance 1 and 6).

Code: `src/genealogy_pro/gedcom/serialize/writer.py` (builds records from rows),
`src/genealogy_pro/gedcom/escape.py` (the 5.5.1 special-character table, both directions),
`src/genealogy_pro/app/export_view.py` (reads the rows, counts what cannot be written),
`src/genealogy_pro/app/gedcom_commands.py` (`gpro gedcom export`).

## Context

Task 1.6 shipped `serialize(parse(tokenize(file)))`: it re-emits the line list it read, byte for
byte. That is the right tool for "give me back the file you just read" — it proves unknown vendor
tags survive. It is the wrong tool for "give me my tree", because the tree is not the file: people
were edited, conclusions accepted or rejected, records retired, evidence added by hand. A re-emitted
parse is whoever's file arrived last.

SPEC §14 acceptance 6 asks for the other thing — a model export that re-imports without loss, with
warnings for everything the format cannot carry. Three ways to build it, and two of them fail
specifications already written.

## Decision

**The writer reads rows, not a parse.** `app/export_view.py` selects live persons, live sources,
live media, and live conclusions, hands frozen records to `gedcom/serialize/writer.py`, and the
writer renders lines through the same `serialize()` that the verbatim path uses. Retired and rejected
rows are filtered in SQL, not in prose.

**5.5.1, not 7.0.** The importer reads 5.5.1; the corpus is 5.5.1; acceptance 6 is a round trip with
this tool. A `2 VERS 7.0` header over a 5.5.1 line list is neither format.

**No clock, no iteration order left to chance.** Record pointers are assigned by sorted id; nothing
in the writer calls `utcnow()`. Two exports of the same database are the same bytes.

**Every record the writer emits gets a `_UID`, and that key is registered in the database in the
same transaction as the file write.** `write_export()` opens `BEGIN IMMEDIATE`, registers the keys
through `ExternalRefRepository` (which appends to the provenance log, SPEC §6 rule 3), writes the
bytes, then commits. If the write fails, the keys are rolled back with it.

## Alternatives considered

- **Re-emit the last imported file.** Rejected: it exports MyHeritage's tree, not the researcher's.
  A person retired here would re-enter someone else's tree as if still alive.
- **Export as a pure read, no `_UID`.** Rejected: without the key, re-importing the file mints new
  people, which SPEC §6 rule 6 forbids outright. The exporter's own records must be matchable on the
  next import.
- **Register the keys first, write the file after.** Rejected: a failed write leaves keys pointing at
  records that were never written, and the next import of a *different* file would match against
  them. Keys and bytes are one transaction or neither.
- **GEDCOM 7.0.** Rejected for now, not forever — mapping doc §11 keeps it as a named deferral. 7.0
  changes the header, the date format and the citation object; shipping half of it would be a format
  that is neither.
- **Skip events GEDCOM cannot round-trip (OCCU, IMIG).** Rejected: a GEDCOM is for other tools too.
  They are written, and the report says this reader does not parse them back yet.

## Consequences

- An export is a write. It appears in the provenance log like any other mutation, so "did this file
  come from this database" is answerable from the audit trail.
- GEDCOM families are not model rows, so they carry no `_UID`: lineage comes back keyed on the people
  in it. Invented keys for families would be fabricated identity, exactly what §12 forbids.
- Fidelity is measured, not assumed. Against the real fixture: 35 people, 13 families, 2 sources and
  30 media objects come back with the same content, all 69 live conclusions and their 90 role edges
  come back, and the 4 citations carrying a QUAY come back with the same QUAY. Evidence rows grow on
  re-import (41 → 77) because mapping doc §3 records both the raw text of a claim's block *and* each
  citation as an extract — that is the reader's rule, not the writer's, and the report says so out
  loud rather than letting the count surprise someone.
- Determinism is enforced by test: two consecutive exports of the same database are byte-identical,
  and a dry run writes no file and registers no keys.
