# ADR-031 — Living-person redaction reads the stored flag, not the calendar

Status: accepted (Task 2.1, SPEC §4, AD-13, SPEC §12). Ratified 2026-11-10.

Code: `src/genealogy_pro/privacy/living.py`, `src/genealogy_pro/privacy/redact.py`,
`src/genealogy_pro/app/privacy_view.py`, `src/genealogy_pro/app/export_view.py`,
`src/genealogy_pro/gedcom/serialize/writer.py`,
`tests/unit/privacy/test_living.py`, `tests/unit/privacy/test_redact.py`,
`tests/integration/test_privacy_cli.py`, `tests/integration/test_export_view.py`.

## Context

SPEC §4 says living people are redacted on export, and AD-13 says a person who may be alive has
their dates, places and quotations withheld. The derivation SPEC §4 gives is a rule over years:
born within the last 140 years and no death record ⇒ treat as living.

That rule has a clock in it. A GEDCOM written today and the same GEDCOM written next year would be
different files — SPEC §12 requires exports to be reproducible, and the round-trip tests compare
bytes.

Three ways out:

1. **Redact on the inference at write time.** Simple, and the file would change when the calendar
   changes. Also silently: the researcher never sees which people a date pushed into the withheld
   set.
2. **Redact on the stored flag only.** Deterministic, because the flag is a row value. But then the
   inference is never applied, and most imported trees have no living flag at all.
3. **Derive, write the derivation down, then let the export read what was written.** Deterministic,
   auditable, and the inference still does its work.

## Decision

**Option 3, with the split made explicit in the code.**

`privacy/living.py` has two functions with different jobs:

- `derive_living(snapshot, statements, reference_year=...)` — the SPEC §4 rule, with the year an
  argument rather than `date.today()`. A person's own stored decision always outranks the rule; the
  rule never overrules a human.
- `judgement_from_record(person_id, label, stored)` — what an export obeys: the row, and nothing
  inferred from it.

`gpro privacy derive` runs the first and writes the result into the person row through
`PersonRepository.update`, so the provenance log carries the reasoning as the change's reason. The
export path reads the second. A redaction is therefore a decision someone made, on a date, with a
stated reason — not a side effect of the machine's clock.

`Redaction` reports every withheld field on every person, and the GEDCOM HEAD carries the rule note
(`AD-13: ... withheld from this file`) plus the database name. A reader of the `.ged` alone knows a
rule was applied and can ask for the opt-out.

## Consequences

- A database nobody derived has no redaction, and that is visible: `gpro privacy living` prints the
  undecidable count, and the export report says how many people were withheld.
- `--include-living` is an explicit opt-out, and the file says so in its HEAD, so a full-detail
  export cannot be mistaken for a redacted one.
- `derive` is idempotent: it writes only where no stored decision exists. Running it twice changes
  nothing, and the provenance log proves it.
- The UI shows the verdict, who made it and the reason (`LivingStatusModel`), never a bare boolean.
