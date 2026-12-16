# Design

## Context

See proposal.md for motivation. Constraints that shape the approach:

- `ai/extraction.py` derives `EXTRACTION_PROMPT_HASH` from its prompt, and CI replays recorded model exchanges (ADR-027).
- `review/intake.py` maps a record type to one claim type and dates it from every extracted date. A migration mapping there would turn a birth year on a manifest into a second migration whose value is a year.
- `validate_field` rejects values shorter than three characters, which includes most ages.
- A proposal has one value, one date and a verbatim extract. It has no field for ship, age or origin.
- `capture/evidence.py` already maps `migration` to immigration evidence, so the review queue can accept it.
- The conflict sweep leaves movement alone, so several arrivals for one person are allowed.
- `parse_date` reads `1950-05-28` but returns `UnparsedDate` for `1950/05/28`, the form CEMLA shows.
- CEMLA results have no destination or origin column. `Puerto` is where the passenger embarked. The page introduces the database as `arribos de inmigrantes a la Argentina`.
- The CEMLA table scrolls sideways: a screenshot can miss later columns, while copied text carries all ten.

## Goals / Non-Goals

**Goals:**

- One arrival corridor shared by the web upload and the CLI
- A path that works with every model server off
- Rows returned as data, so a later results table needs no new extraction

**Non-Goals:**

- Changing the existing extraction prompt, scoring policy or database schema

## Decisions

**1. A separate extractor and prompt.** `ai/arrivals.py` has its own prompt and hash and reuses `CitationPackage` and the validation errors. Alternative: add a field group to `extract_record`. Rejected because it changes the prompt hash and the request bytes of the recorded fixtures, and ties manifest rows to a flat per-page structure.

**2. The row is the unit of grounding.** Name, age and origin must occur in the row's quote. Ship, arrival date and destination may also come from a heading quote. Checking against the whole transcript would let a model pair one passenger's name with another's origin. Age is checked as a whole number inside the row quote, not through the three-character minimum.

**3. Parse delimited text before asking a model.** `review/arrivals.py` recognises tab, semicolon and comma tables with a header alias list (`nombre`, `apellido`, `edad`, `procedencia`, `lugar de nacimiento`, `puerto`, `barco`, `buque`, `vapor`, `fecha de arribo`, `fecha de llegada`, `destino` and English equivalents). Separate surname and given-name columns are joined. Unknown columns stay in the quote and are otherwise ignored. One page sentence is also recognised, CEMLA's `arribos de inmigrantes a la <place>`: it fills the destination as a heading quote, only when it is part of the submitted text. A header line followed by data is required, so prose is not mistaken for a table. Lines before the header, lines without the delimiter after the rows and a trailing empty column are ignored. A result count such as `Se obtuvieron 12 resultados` is compared with the rows read, because CEMLA pages its results. These proposals record the parser's name and a hash of the alias list as `model_id` and `prompt_hash`, with no confidence figure.

**4. Match rows to the selected person, without a new threshold.** Use `compare_names` with the bound pack's variant rules. A row matches when the surname score reaches `MIN_PAIR_SIMILARITY` and the given-name score is either unknown or reaches it too. Several matches are marked uncertain but not grouped with `match_group_id`: two rows can be two real voyages, and grouping would reject one when the other is accepted.

**5. Use the existing proposal shape.** `claim_type` is `migration`, `value` the destination or empty, `event_date` the arrival date, `extracted_text` the column header line or heading quote followed by the row. A year-first numeric date is rewritten with hyphens so `parse_date` can read it; every other form is kept as written. The reviewer can type the destination when accepting, through the existing correction. Ship, age, origin, birth place and departure port survive in the extract. Alternative: a new JSON column. Deferred, because it needs owner approval as a schema change and nothing queries those fields yet.

**6. Source type.** `passenger_manifest` stays as is. `immigration_record` and `immigration_manifest` are stored as `immigration`. Both are already in `MIGRATION_SOURCE_TYPES`, so migration analysis needs no change.

**7. Route by record type before generic intake.** The three arrival types are declared once in `review/arrivals.py`. `app/document_intake.py` and `app/transcribe_commands.py` branch on that set. Pasted text is written to a staged `.txt` file so it follows the same media and source path as an upload.

**8. Model rows are written as a machine actor.** Model-derived proposals use `ActorKind.AI_SUGGESTION`, as `gpro ai transcribe` does.

## Sample input

Layout of a CEMLA results page as copied from the browser. The person and places are invented; columns are separated by tabs and each table line ends with one.

```text
Arribo de Inmigrantes
Acceda a consultar on-line la base de datos más completa sobre arribos de inmigrantes a la Argentina
Mostrar 
10
 registros
Filtrar resultados: 
Apellido	Nombre	Edad	Estado Civil	Nacionalidad	Lugar de Nacimiento	Profesión	Fecha de Arribo	Barco	Puerto	
FERREIRO	MANUEL	19	S	ESPAÑOLA	PONTEVEDRA	JORNALERO	1950/05/28	CONTE GRANDE	GENOVA	
Se obtuvieron 1 resultados - Mostrando de 1 a 1AnteriorSiguiente
```

## Risks / Trade-offs

- [Other sites use headers the alias list lacks] → CEMLA's are taken from a real page. An unrecognised table is reported, not guessed.
- [A heading value is attached to a row it does not govern] → The heading quote is in the extract the reviewer reads before accepting.
- [A CEMLA table copied without the page heading has no destination and stays off the map] → Copy from the heading down, or type the destination when accepting.
- [A screenshot of the page loses the ship and arrival date] → The upload screen asks for copied text for results tables.
- [Submitting the same text twice queues duplicates] → Existing intake behaviour. Not changed here.
- [Ship and origin cannot be searched] → Revisit with the results table change.

## Migration Plan

No data migration. Reverting the code restores the previous behaviour; accepted claims are ordinary `migration` claims and stay valid.

## Open Questions

- Should ship, age and places get structured storage when the results table is built?
