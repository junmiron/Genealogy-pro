# MyHeritage GEDCOM export — observed profile

Source: one real export from the user's MyHeritage tree, analysed **structurally only** (no personal
values are reproduced here). File kept locally at `tests/fixtures/gedcom/myheritage_sample/` and
gitignored. This document is what Task 1.5 builds against; when a future export differs, update this file.

## Format envelope

| Property | Observed | Consequence for the tokenizer |
|---|---|---|
| Producer | `HEAD > SOUR MYHERITAGE`, `VERS 5.5.1` | GEDCOM **5.5.1**, `FORM LINEAGE-LINKED` |
| Encoding | `CHAR UTF-8`, file is **UTF-8 with BOM** | Strip the BOM on read; never assume ANSEL for this producer |
| Line endings | CRLF, no bare LF | Preserve on export (round-trip fidelity = byte-stability test) |
| Language | `LANG Spanish` | Name/place tokenising defaults to Spanish/Galician rules |
| RTL marker | `_RTLSAVE RTL` | Vendor tag; preserve verbatim |

## Contents (counts, not content)

35 `INDI`, 13 `FAM`, **1** top-level `SOUR` record, 49 records total. No duplicate ids, no dangling
pointers, **no `CHAN` records**, **zero `NOTE` records anywhere**.

## Vendor tags — must survive round-trip verbatim

| Tag | Count | Why it matters |
|---|---|---|
| `_UID` | 48 of 49 records | **Stable external identity.** Enables re-import to *update* rather than duplicate (see below). |
| `_UPD` | 39 | Last-modified timestamp per record; useful for conflict detection on re-import. |
| `RIN` | 49 | MyHeritage internal record number. |
| **`_MARNM`** | **9** | **Married surname.** Genealogically significant — a woman may appear under both surnames in Galician records. Must map to an alternate surname / name variant, never be dropped. |
| `_PHOTO_RIN`, `_PARENTRIN`, `_PERSONALPHOTO` | 30 / 14 / 14 | Media linkage and person-photo flag. |
| `_PRIM`, `_CUTOUT`, `_PRIM_CUTOUT`, `_POSITION`, `_FILESIZE` | 14–30 | Display/crop metadata. Opaque payload; preserve as-is. |
| `_PROJECT_GUID`, `_EXPORTED_FROM_SITE_ID`, `_TYPE`, `_MEDI` | HEAD / SOUR level | Provenance of the export itself — record it on the import batch. |

## Media

30 `OBJE` records whose `FILE` is an **https URL to a `.jpg` hosted by MyHeritage**, not a local path.
No embedded `BLOB`. So:

- `MediaObject` needs both `url` and `path`; the URL is provenance and must survive even after caching.
- An explicit, user-triggered "download into local library" action is required — nothing fetches silently.
- **Parser trap:** `HEAD > 1 FILE` also matches a naive `FILE` scan (here it holds the export banner text).
  `FILE` handling must be scoped to `OBJE`, not treated globally.

## Citations and QUAY

Only **4** `SOUR @ptr@` references exist in the whole tree, all carrying `QUAY 3` with `DATA`/`TEXT`.
One inline `SOUR MYHERITAGE` line at HEAD level (producer, not a citation).

- Where `QUAY` is present, **read it** rather than inferring a tier; default by source type only when absent.
- Inline `SOUR <text>` (no pointer) must become a real `Source` record — never discarded as noise.

## Data-completeness reality of this tree

| Signal | Count |
|---|---|
| Individuals with **any** source pointer | **4 / 35** |
| Individuals with **no source at all** | **31 / 35** |
| `BIRT` events | 21 (15 with a date, 21 with a place) |
| `DEAT` events | 8 |
| `RESI` | 5 |
| `CHR`, `BURI`, `OCCU` | 0 |
| Research notes anywhere in the file | **0** |

All 20 `DATE` values are exact `D MON YYYY`. This export contains **no** `ABT`/`BEF`/`AFT`/`INT`/`BET…AND`
examples, so approximate-date handling cannot be validated against MyHeritage output — Task 0.3 needs its
own corpus (invented cases plus real parish/civil phrasing), and how MyHeritage encodes approximate dates
remains **unverified**.

## Design requirements this produced

1. **Idempotent re-import via `_UID`.** Store an `external_ref(provider_id, tag, value) → entity_id` map.
   Re-importing an updated export must update in place and report changes, never mint duplicate people.
2. **Married names are first-class.** `_MARNM` → alternate surname + name-variant edge, searchable both ways.
3. **Remote media model.** URL-carrying `MediaObject`, optional local cache, provenance keeps the URL.
4. **Round-trip fidelity targets:** BOM handling, CRLF, and all 17 vendor tags preserved verbatim; the
   byte-stability property test (import → export → import) uses a faked-content file reproducing this shape.
5. **Coverage-first framing.** Under evidence-first storage, 31 of 35 people arrive as `HYPOTHESIS` with no
   evidence — correct, but it must land as a ranked research-gap report rather than an empty-looking app.
   The dashboard's headline number is source coverage, not person count.
