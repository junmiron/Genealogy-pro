# Living people, exports, and erasure

AD-13 makes living-person privacy a module rather than a checkbox. This is the rule as the code
applies it, on every surface a file can leave the machine through.

## The verdict is three things, and the tool shows all three

`gpro privacy living` prints, for each live person:

- **stored** — what the row says. This is what an export obeys.
- **derived** — what the rule would say from the records on hand.
- **effective** — the stored value if a person set it, otherwise the rule's answer.

The rule (SPEC §4): a death conclusion with a year closes a life. Otherwise, a birth year inside
`LIVING_WINDOW_YEARS` (100) with no death record means living. Anything else is `undecidable`.
Absence of a death record is never read as evidence of death, and a person with no birth year and
no death record is not guessed either way.

Only a decided `yes` redacts. `undecidable` is exported in full and counted in the export report as
"person(s) the living rule could not place" — withholding detail from someone the records cannot
date would make the file a guesser, which is the failure SPEC §6 rule 2 forbids for a model. If you
want the rule to decide them, `gpro privacy derive --year 2026` writes the inference into the row
with the reason beside it, and the export then obeys it.

```bash
uv run gpro privacy living --year 2026              # read-only report
uv run gpro privacy decide PER-... --yes --note "she telephoned me"
uv run gpro privacy derive --year 2026 --dry-run    # what the rule would write
uv run gpro privacy derive --year 2026              # write it, with the reason in the audit trail
```

`decide` writes a human verdict into the row. `derive` writes the rule's verdict **only where no
verdict exists** (SPEC §6 rule 1). Once a person has decided, the heuristic never speaks over them,
and a re-run of `derive` changes nothing.

## Why the export reads the row, not the calendar

An export that inferred living status from `date.today()` would produce a different file in July
than in January from the same database. SPEC §12 demands a deterministic export, so the writer
reads the stored flag and stops there (ADR-031). The inference is a separate, reviewable step that
writes a row and an audit entry — `gpro privacy derive` — and nothing else.

## What is withheld

For a person flagged living, an export drops their events, dates, places, quoted text and married
name variants. Names, relationships and the `_UID` identity key stay: the file still connects the
person to the family, and re-importing it still finds the record instead of minting a duplicate.

Every withheld field is counted and reported. The `HEAD` carries a rule note:

```
AD-13: dates, events, places and quotations for people flagged living are withheld from this
file; `gpro gedcom export --include-living` writes them.
```

So a reader of the `.ged` knows a rule was applied, without opening the tool that produced it.

The opt-out is explicit and says so in the file:

```bash
uv run gpro gedcom export full.ged --include-living
# HEAD > NOTE: AD-13 redaction was not applied: living people are written in full.
```

## Every surface, checked

| Surface | Redacted by default | Proven by |
|---|---|---|
| `gpro gedcom export out.ged` | yes | `tests/integration/test_export_command.py` |
| `GET /api/export/gedcom` | yes; `X-Redacted-Persons` header | `tests/integration/test_export_api.py`, `tests/e2e/test_browser_paths.py` |
| `gpro report person <id>` | yes — chronology rows say "date withheld" | `tests/integration/test_report_cli.py` |
| `GET /api/persons/{id}/report` | yes | `tests/integration/test_report_api.py` |
| `gpro report argument <claim>` | yes — living witnesses' quotations replaced, document still named | `tests/integration/test_report_cli.py` |
| `gpro privacy export <person>` | **no, by design** | see below |
| `gpro ai draft <claim> --out draft.md` | yes — a living subject's quotations are withheld from the prompt sent to the model server *and* from the saved file | `tests/integration/test_ai_draft_cli.py` |

## What is deliberately not redacted, and why

| Surface | Redacted? | Reason |
|---|---|---|
| `gpro chain <claim>` | no | A terminal read of your own corpus, not a file leaving the machine. Redacting it would hide the very evidence the researcher is adjudicating. |
| `gpro conflicts` | no | Same: an in-app view, and a contradiction you cannot read is a contradiction you cannot resolve. |
| `gpro db backup` (JSONL) | no | A backup that drops fields is not a backup. AD-13 protects what is *shared*; the archive is what you restore from, and it is a local file under `data/`. |
| `gpro privacy export <person>` | no | It is the data subject asking for their own record (GDPR Art. 15). Redacting the subject's own dossier would withhold their data from them. |

The line is drawn at the file that leaves the machine, not at the screen that shows it. A GEDCOM
you send to a cousin and a report you print at a family reunion carry living detail only if you
say so; the tool you are looking at always shows you the truth about your own research.

## Erasure is a tombstone

```bash
uv run gpro privacy erase PER-... --dry-run     # see the scope first
uv run gpro privacy erase PER-... --reason "subject request"
```

`DELETE` would break foreign keys, orphan the audit trail and make the backup a lie. Erasure
retires the person and every live row that says something about them — conclusions, media links,
name variants, contradictions, queued proposals — in one transaction, dependents first, so no
live row ever points at a retired one (SPEC §6 rule 4). Every retirement writes a provenance entry
with the reason and the actor.

There is no un-erase command. That is deliberate: undoing an erasure is a decision a person makes
in the records, not a flag a tool flips. The retired rows are still in the database and still
visible to the data subject through `gpro privacy export`, which is the Art. 15 answer the Art. 17
request was made against.

## Deferred

The OS-keyring credential store is M3, with the archive connectors that need it. Today the tool
stores no credentials at all: SPEC §4 decision 4 keeps credentialed APIs out of v1, and the AI
bridge talks to a model server over a base URL you supply on the command line. The one privacy
rule that matters for secrets is SPEC §12's: nothing that identifies a living person is ever
committed — `data/`, `exports/` and every redaction-optional GEDCOM are gitignored.
