# GEDCOM ↔ domain mapping (shared by Tasks 1.5 and 1.6)

**Status:** written 2026-10-26 at the start of Task 1.5, before parser and serializer work was split
(plan.md coordination rule). The serializer in Task 1.6 must re-export from this mapping without loss;
if a future export differs from [myheritage-export-profile.md](myheritage-export-profile.md), update
this file first.

Build target: the observed MyHeritage profile (GEDCOM 5.5.1, UTF-8 with BOM, CRLF, `LANG Spanish`,
35 INDI / 13 FAM / 1 SOUR / 49 records, 17 vendor tags, 30 remote-media OBJE). Spec anchors: SPEC §4
(entities, import identity), §5 (tiers and QUAY), §7 (record vocabulary belongs to packs), §12
(never fabricate; ask first on migrations).

## 0. What this document decides — and what it defers by name

Decides: envelope handling · record-to-entity mapping · identity and idempotent re-import · the
evidence model for imported trees · QUAY/tier rules · names, dates, places · media · FAM→claims ·
the repair-findings catalogue · the coverage-gap report definition · the round-trip fidelity contract.

Defers (each with its task): person↔media association (Task 1.7) · NOTE/CHAN semantics beyond
verbatim preservation (Tasks 1.7/1.10) · event tags other than BIRT/DEAT/RESI/MARR as claims
(Task 1.8 record-type catalogues) · GEDCOM 7.0 export from the model (Task 1.16, with the rest of the
export surface) · place resolution and identity merging of imported persons with pre-existing ones
(M3).

## 1. Envelope

| Input | Handling |
|---|---|
| BOM | Stripped on read; presence recorded in the report (`bom_present`). The serializer re-emits it — byte-stability is a fidelity target, not an accident. |
| Encoding | Decoded strictly as UTF-8. Never assume ANSEL for this producer (profile: `CHAR UTF-8`). A decode failure raises an `encoding_issue` error finding and aborts before any structural parse — guessing an encoding would corrupt names silently, which is the one corruption this project exists to prevent. |
| Line endings | CRLF expected; bare LF/CR tolerated without a finding (other producers differ). The tokenizer records what it saw so the report can say; the serializer emits CRLF by default (the observed producer's envelope). |
| `HEAD > CHAR` / `VERS` / `FORM` / `LANG` | Report metadata only. `LANG Spanish` is consistent with the name/place tokenising defaults already in `normalization/`. |
| `HEAD > SOUR <text>` | **Producer identity, not a citation.** Becomes the `Provider.name` (as written). Treating it as a Source would mint a document that cites nothing — profile trap #1. |
| `HEAD > FILE` | Export banner text. Preserved verbatim on the head's extra lines; **never** treated as media — `FILE` handling is scoped to OBJE records, not scanned globally (profile trap #2). |
| HEAD vendor tags (`_PROJECT_GUID`, `_EXPORTED_FROM_SITE_ID`, `_TYPE`, `_MEDI`) | Provenance of the export itself: preserved verbatim on the head's lines, and the provider name plus the content hash identify the batch. Deliberately **not** written to `external_ref`: that table's key is `(provider_id, tag, value)`, a tree's project GUID repeats on every export of the same tree, and a second export would then have no slot for its own batch. |

## 2. The file itself is a source

An imported GEDCOM is a document: an assembled, user-generated collection. A lineage-linked GEDCOM
is somebody's tree whatever archive records it may cite inside, so every source row created by an
import carries tier `USER_GENERATED_TREE` (T4) — the format's own semantics, not a MyHeritage
special case.

One Source row per distinct file content:

- **Provider** find-or-created by name as written in `HEAD > SOUR`, kind `TREES` (no `SOUR` → name
  `"Unknown"`). Tree providers emit hypotheses only (AD-9): nothing imported may ever be `PROVEN`
  on tree evidence alone, and the gate enforces that at write time (ADR-013).
- **Title** `GEDCOM export from <provider>`; **citation** `<title>; file '<basename>'; sha256 <full>`.
  The full content hash makes the citation a stable identity.
- `created_or_published` stays NULL — never derived, never backfilled (ADR-007). `retrieved_at` is
  the import time; that is when *we* saw it, and scoring knows the difference.
- **Identity:** `external_ref(provider_id, 'export_sha256', <sha256 of file bytes>) → source id`.
  Re-importing an unchanged file reuses the row. An updated export is a different document and gets
  its own row; the old one stays as history rather than being overwritten (§12).

**Consequence — the coverage-first framing (M1 acceptance 1a).** Every fact extracted from any
record becomes Evidence citing this source, so 100% of imported data has a complete §4 chain
(`Source → Evidence → Claim`). The 31/35 unsourced individuals arrive as `HYPOTHESIS` claims whose
only witness is the tree itself — visible in every explanation ("not proven: 0 authority-backed
sources"), which is exactly what must be presented as a ranked research-gap report instead of an
empty-looking app.

## 3. Record mapping

| GEDCOM | Domain | Notes |
|---|---|---|
| `INDI` | `Person` + one `external_ref` row (`_UID`) | Names are identity fields, not claims: the person row is the searchable record; assertions about a person live in claims. |
| `NAME` | `person.normalized_name` = raw text; `given_name` / `surname` from `parse_name()` | The observed form is GEDCOM_SLASH (`José /Fouron Bar/`). `given_name` joins the given tokens with spaces; `surname` keeps the **full compound as written** ("Pérez Seoane") — the two-surname model stays intact in the string, and token-level structure comes from `parse_name()` when matching needs it. |
| `_MARNM` | `name_variant(person_id, variant_name=<value>, kind='married')` | Deduped by `(person_id, variant_name)`. Never dropped: a Galician woman is indexed under her paternal and married surnames in different records (profile design requirement 2). MyHeritage nests it as a level-2 line under `NAME`; this tool's own export writes it as a level-1 tag. Both spellings are read, and a file stating the same name both ways yields one variant. |
| `SEX` | `person.sex` as written (`M`/`F`) | Other values are stored verbatim too — interpreting record vocabulary belongs to packs (§7), not to the importer. |
| `BIRT` / `DEAT` / `RESI` (with `DATE` and/or `PLAC`) | `Claim(type, subject=person, status=HYPOTHESIS, event_date=<raw DATE>, value=<raw PLAC>)` + `place_candidate` upsert when a place is stated + evidence (§2 tree extract) | Raw strings stored verbatim; parsing happens on demand in `normalization/`. Multiple blocks of the same type become **separate competing claims** (dedup key includes date and place, §4). Event tags beyond these three are preserved verbatim and reported as "preserved, not yet mapped" — the target corpus has zero of them, so nothing is lost today. |
| `FAM` | One `Claim(PARENT_CHILD)` **per child** + one `Claim(MARRIAGE)` per family | Parent-child: subject = child; role edges `{child, father←HUSB, mother←WIFE}` — stated positions straight from HUSB/WIFE (ADR-012), plain `parent` only when the record states parenthood without a position. Marriage: subject = HUSB if present else WIFE (deterministic rule); roles `husband`/`wife`; `event_date`/`value` from the `MARR` block when present, otherwise the claim carries no date/place and says so. |
| `FAM > _UID` / `RIN` / `_UPD` | one `external_ref` row (`_UID`) pointing at the **marriage claim** id | A family has no entity of its own (its structure *is* the claims); the marriage claim is the stable anchor that lets a re-import diff report "this family lost/gained a child" instead of silently duplicating edges. |
| `SOUR @Sx@` record | `Source` row: title/citation from `DATA > TEXT` (plus `AUTHR`/`PUBL` when stated), else the label fallback `Source <id>`; `created_or_published` from a stated `PUBL` date, else NULL | Tier T4 by type (§2). A source record inside a tree import is part of the assembled collection; its own authority is established later through review or connector work, never inferred at import. |
| `1 SOUR @ptr@` reference (INDI/FAM level) | Evidence on **every claim** of that record's person/family: `extracted_text` = the reference's `TEXT`/`DATA` subfield text as written (fallback: the pointer line verbatim); `CitationAssertion(quality=QUAY when present, note=same text)` | GEDCOM scopes a record-level citation to the whole individual or family; we follow the format's own scoping rather than inventing a narrower one — which event a linked record covers cannot be known without reading its text (Task 1.11 territory, and even then it goes through review). The over-attribution risk stays visible: the provenance inspector shows exactly which document supports each claim, so a baptism cited for a death claim is correctable in the review queue. QUAY is read when present, never inferred; absent → `quality` NULL ("nothing asserted"). |
| `OBJE` (level-0 record or inline under INDI/FAM/SOUR) | `MediaObject(url=<FILE value>, mime_type=<FORM when stated, else suffix guess>)` + `external_ref(_UID)` for a level-0 record; an inline block has no record id and is identified by its URL | **`FILE` scoped to OBJE only** (§1). Both shapes the format allows are read; MyHeritage writes its 30 photos inline, so ignoring inline blocks would silently drop them. An inline `1 OBJE @O1@` pointer names the level-0 object and is not a second one; the same URL seen twice is one media row. MIME comes from the producer's own `FILE > FORM` when it states a MIME type, else from the URL suffix (`.jpg`→`image/jpeg`, `.png`→`image/png`, `.pdf`→`application/pdf`), else `application/octet-stream` — the last two are content-type guesses, labelled as such. No bytes are fetched: fetching into the library is an explicit user action (Task 1.7). Vendor tags `_PHOTO_RIN`/`_PARENTRIN`/`_PERSONALPHOTO` etc. stay verbatim on the **parsed** record's lines, but they are not stored: `media_object` keeps a file, a type, a content hash and an identity key, and a producer's crop/position/size is display metadata, not research. A rebuilt export therefore cannot reproduce them, and `gpro gedcom export` names that loss in its report rather than leaving it silent (SPEC §12); person↔media association is deferred (§0) because no link table exists yet. |
| `NOTE` | Preserved verbatim, not mapped to an entity in v1 | Zero in the target corpus. Notes become evidence through the capture/transcription path (Tasks 1.7/1.10), where a human reviews them; importing note text as auto-evidence would be the forbidden behaviour. |
| `CHAN` | Preserved verbatim if present | Absent in the target corpus. |

## 4. Identity and idempotent re-import

`external_ref(provider_id, tag, value) → entity_id`, provider-scoped because two producers may mint
the same string:

| Tag | Entity it anchors |
|---|---|
| `_UID` | person / source / media object / marriage claim (per record type) |
| `export_sha256` | the tree source (§2) |

`RIN` and `_UPD` are deliberately not written. Both are producer-internal — a record number and a
last-modified timestamp — and neither is unique across different exports from one provider, while
`external_ref`'s primary key is `(provider_id, tag, value)`: two records sharing a timestamp, or two
trees whose numbering overlaps, would collide on the second write. Both stay verbatim in the parsed
model for the serializer and for a future conflict check that has somewhere to put them. Identity
rests on `_UID`, which the producer keeps stable across exports of the same tree.

An inline `OBJE` block is not a record and states no `_UID`; its identity is its URL. A level-0
`OBJE` without `_UID` falls back to the same URL key. Sources without `_UID` fall back to
`SourceRepository.find_identical` (their own title/citation), which is why the report says they are
matched "by their own text" rather than claiming they will duplicate.

Re-import algorithm (one transaction):

1. Provider find-or-create; tree source via its `export_sha256` ref — created only when the file
   content is new.
2. **Persons by `_UID`.** A record without `_UID` creates a fresh person on every import and raises
   a `record_without_uid` warning naming it: names are not identifiers (§4), so there is no honest
   key to match on, and M3 identity-resolution exists precisely to merge such duplicates through the
   review queue. Never silent.
3. **Claims by content key**, reusing any live claim that matches: parent-child =
   `(subject, type, frozenset{(person_id, role)})`; marriage = `(type, frozenset{spouse ids})`;
   event claims = `(subject, type, event_date, value)`. Missing supports are attached to the reused
   claim. Event data that *changed* between exports arrives as a competing claim — never an
   overwrite (§12: never overwrite retrieved records; §4: conflicting evidence is allowed by design).
4. **Evidence by `(source_id, extracted_text)`** — reuse the live row.
5. `name_variant` by `(person_id, variant_name)`; `place_candidate` by `raw` (schema UNIQUE index).
6. Person field changes on re-import (name/sex/birth-year/death-year) go through a new
   `PersonRepository.update()` — one provenance event per changed person, unchanged fields untouched.

**No-op guarantee:** importing the same file twice writes zero new rows and performs zero updates
for every record that carries a `_UID`; the one exception is step 2's unidentified record, which
cannot be matched and is duplicated with a warning. Pinned by integration tests on the synthetic
profile fixture, both as committed and with a `_UID` added to its unidentified record.

## 5. QUAY → tier / quality rules

- `Source.tier` is set from **source type**, never from QUAY: inside a tree import every source row
  is T4 (§2). "Default by source type only when absent" (profile) is therefore the *only* tier rule
  an importer applies.
- QUAY on a reference → `claim_support.quality` via `CitationAssertion`, as written (0–3; out of
  range → error finding, quality NULL). Scoring reads it per Task 1.2: an asserted citation quality
  can demote but **cannot promote** T4/T5 — so "QUAY 3" typed into a tree citation is recorded and
  visible in the provenance inspector, and still scores as tree evidence (the ratified rule that
  typing 3 into a web-tree citation does not make it primary).
- QUAY absent → `quality` NULL; the tier applies.

## 6. Names, dates, places

- **Names:** §3 table. `_MARNM` additionally requires searchability in both forms (profile design
  requirement 2) — see §7 for the index gap this exposes.
- **Dates:** raw string verbatim on `claim.event_date`. `person.birth_year` / `death_year` are index
  fields derived via `parse_date()` + `anchor_of().year` when parseable; unparseable → NULL plus an
  `unparsed_date` warning finding (the text is preserved and flagged for review — never "fixed",
  §12). The claim remains authoritative; the year field only makes lists sortable.
- **Places:** PLAC raw text goes to two places on purpose: a `place_candidate` row upserted by `raw`
  (the resolution queue, M3) and `claim.value` (the display field — the existing test convention for
  event claims stores the place in `value`). `claim.place_id` stays NULL until resolution; a
  resolved Place replaces both through the resolver's path.

## 7. Media and search — two schema gaps found while planning (SPEC §12: ask first)

Both are small migrations, proposed together so the import can land in one gated step:

**Gap A — `media_object.sha256` is NOT NULL.** The column is documented as a content address
(`CHECK (length(sha256) = 64)`), but a remote object has no bytes to hash. The M0 test convention
(all-zeros placeholder for URL rows) collides on the second URL row under `UNIQUE`, so the schema as
written cannot hold more than one URL-only media object — and the target corpus has 30.

- **Option A (recommended):** migration makes `sha256` nullable (`CHECK (sha256 IS NULL OR
  length(sha256) = 64)`). Remote rows store NULL = "no local bytes yet"; identity comes from
  `external_ref(_UID)` and the URL; when Task 1.7 fetches content, the real byte hash is written in
  place. Honest NULL matches the schema's own convention ("NULL means nobody stated it"); no
  fabricated value sits in a column documented as content address.
- **Option B (no migration):** store `sha256(url bytes)` as an identity anchor, documented as such.
  Works today; repurposes the column's meaning and must be replaced when real bytes arrive.

**Gap B — married names are not searchable.** `person_fts` indexes only the person row's own name
columns; `name_variant` rows are outside every FTS table, so "searchable in both forms" (profile) is
not met by the current index. Proposed: a small migration adding an external-content
`name_variant_fts` over `variant_name` with the same triggers and tokenizer as 0003. Declined
fallback: SQL-join search without FTS (slower, and accent-folding would need to happen in Python).

## 8. Repair findings catalogue

| Code | Severity | Meaning · action on import |
|---|---|---|
| `encoding_issue` | error | File undecodable as UTF-8 → abort before anything is written. |
| `empty_file` | error | No records at all → abort. |
| `malformed_line` | error | Line fails the `LEVEL TAG [VALUE]` grammar; excluded from structure, quoted in the report with its line number and raw text. |
| `level_jump` | warning | Substructure deeper than parent+1; lines preserved under the enclosing record, flagged. |
| `duplicate_record_id` | error | Second occurrence of an id: both kept in the parsed model (round-trip safe); import uses the first for identity and skips creating entities from the second, naming it in the report. |
| `dangling_pointer` | error | `@ptr@` with no matching record; the reference is skipped on import and named in the report. |
| `unknown_top_level_tag` | warning | Level-0 tag outside HEAD/INDI/FAM/SOUR/OBJE/NOTE; preserved verbatim, not imported as an entity. |
| `vendor_tag_preserved` | info | Census of `_TAG`s kept verbatim — the round-trip contract working as designed, reported so a researcher can see it rather than assume it. |
| `unparsed_date` | warning | A DATE value `normalization/` cannot read; stored raw on the claim, flagged for review. |
| `record_without_uid` | warning | No stable identity (§4): a person is created fresh each import; a source or media object is matched by its documented fallback key (its own text / its URL). Named in the report either way. |
| `record_without_name` | error | INDI with no NAME → preserved, not imported: a person needs a searchable name, and a placeholder would be fabricated. |
| `family_without_spouse` | error | FAM whose HUSB/WIFE are absent or dangling → preserved, not imported: no subject for the marriage and no parent for the children. |
| `media_without_file` | error | OBJE with no FILE → preserved, not imported: a media row must point at a file or a URL. |
| `invalid_quay` | error | QUAY outside 0–3 → the citation is kept and its quality stays unasserted (§5). |

**Import exit semantics:** 0 = wrote (or dry-run) with zero error-severity findings — warnings are
allowed and printed; 4 = aborted, or any record was skipped because of an error finding. `--dry-run`
writes nothing and prints the same report plus what would be created/updated/reused.

**Progress (SPEC §13):** a stage of 1,000 records or more announces itself every 1,000 records and
once at its end (`records`, `people`, `claims`, `media`, `places`) on **stderr**, so the report on
stdout stays pipeable. Files smaller than the threshold print nothing: a 35-person tree finishes in
milliseconds, and a heartbeat for it is noise.

## 9. Coverage-gap report (M1 acceptance 1a)

Computed over imported persons after the write (`inspect` previews it from the parse alone, no DB):

- **Gap kinds per person:** `no_source` — no live claim supported by a non-user-generated source;
  `no_birth_date`; `no_death_record`; `no_place` — no event claim carries place text or a resolved
  place.
- **Ranking:** unsourced first, then most gaps, then person id (deterministic).
- **Cheapest next step** per gap: deterministic canned advice keyed on what exists — e.g. has a birth
  place but no date → "look for the baptism/civil record at <place>"; nothing at all → "establish
  the parish or municipality of origin". Advice is a starting-point string, not research; no AI in
  this path (SPEC §12: deterministic core).
- **Output:** ranked list to stdout; a compact summary stored under `meta` key `gedcom.last_import`
  (JSON) so the dashboard headline can be source coverage rather than person count.

## 10. Round-trip fidelity contract for Task 1.6

- Every parsed record retains its **complete ordered line list verbatim** — known and unknown tags
  alike (`GedcomLine`: level, tag, value, line number). Structured fields are extracted *on top of*
  the lines, never instead of them; that is what makes "lossless preservation of unknown vendor tags"
  a property rather than a hope.
- The serializer re-emits from the line lists, in source order (HEAD first in any valid file), so a
  MyHeritage file re-exported byte-matches its input (property test on the synthetic profile fixture).
- **The envelope follows the source**: BOM when the input had one, the same line ending, blank lines
  in place, and the same final terminator. `serialize(parsed, bom=..., newline=...)` overrides that
  when a file is written for a consumer expecting one shape; a mixed-ending source is classified by
  the tokenizer and written with a single ending, since one per file is all GEDCOM allows.
- Two losses the serializer cannot undo, both already visible in the repair report: a malformed line
  has no model entry (MALFORMED_LINE names it), and a mixed-ending source comes out with one ending
  (the envelope line reports the mix).
- **Model identity** (M1 acceptance 1): import → export → import yields an identical model
  (records, fields, refs) — pinned as a property test in Task 1.6 against a faked-content file that
  reproduces the observed shape.

## 11. Not yet mapped (named deferrals, with their tasks)

- Person↔media association — no link table exists; Task 1.7's media library defines it. OBJE records
  import standalone with all vendor tags preserved verbatim until then.
- NOTE → evidence text — capture/transcription path (Tasks 1.7/1.10); preserved verbatim meanwhile.
- CHAN — absent in the target corpus; preserved if present.
- Event tags beyond BIRT/DEAT/RESI/MARR as claims — arrive with region packs' record-type catalogues
  (Task 1.8); preserved verbatim and reported until then.
- GEDCOM 7.0 export from the model — still deferred. Task 1.16 shipped the 5.5.1 writer
  (`gedcom/serialize/writer.py`): it reads the domain model, emits `_UID` identity keys, and reports
  every field the format cannot hold. A 7.0 line list is not a relabelling of a 5.5.1 one (the
  header, the date format and the citation object all differ), so the 7.0 writer remains a named
  deferral rather than a flag on the existing one.
- Place resolution; identity merging of imported persons with pre-existing ones — M3.
