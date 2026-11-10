# Region packs — how a geography becomes data

SPEC §7: adding a country must not require code changes. A pack is a validated YAML file under
`packs/<locale>/<region>/pack.yaml`, and the engine reads pack fields instead of hardcoding a
country. This document is the contract: what a pack may declare, which declarations the engine
actually consumes today, and how to add one.

## Choosing a pack for a database

A pack is a property of the database, not of a record. Nothing guesses it from a surname, a
provider or a place string — a tool that inferred "this is Galician, so fold `ue`→`o`" would move
confidence numbers without anyone deciding to.

```text
gpro pack list  --db family.db            # what exists, and what this database is using
gpro pack show  es-ES.galicia             # one pack's declarations, straight from the file
gpro pack set   es-ES.galicia --db family.db
gpro pack clear --db family.db
```

`pack set` loads and validates the pack before it is stored, so an invalid pack can never be
bound. The id lives in the `meta` key/value table under `active_pack` (`storage/pack_binding.py`)
— no migration, and no `ProvenanceEvent`, because choosing a reading vocabulary is bookkeeping,
not a research decision. With no pack bound, the shipped defaults apply.

Pack files are found in `packs/`, or in `$GPRO_PACKS_DIR` if that environment variable is set.
`--packs-dir` overrides per invocation. Ids are written with a dot (`es-ES.galicia`) and live on
disk in a directory named with a slash (`packs/es-ES/galicia/`); both spellings resolve.

## What the engine reads

| Pack field | What the engine does with it today | Where |
|---|---|---|
| `months` | date parsing on import, on the person page, and in scoring's event-to-document distance | `storage/pack_binding.py` → `gedcom/mapping.py`, `app/person_page.py`, `evidence/rescoring.py` |
| `record_types` | validated and listed by `pack show`. The review queue's record-type→event map is hardcoded in `review/intake.py`; a test pins every mapped id to the shipped packs. The declared tiers are **not** applied to a score | `packs/loader.py`, `app/pack_commands.py`, `review/intake.py` |
| `name_variant_rules` | validated against the rule registry — an unregistered id fails the load | `normalization/names.py` |
| `hypocorisms`, `place_levels`, `catalog`, `place_authority`, `corridors`, `providers_free`, `naming` | validated and printed; no shipped read path applies them yet | `packs/loader.py`, `app/pack_commands.py` |

That table is the honest state, not an aspirational one. A pack's month spellings change what the
tool can read: with `es-ES.galicia` bound, `12 xaneiro 1884` parses; with nothing bound it is a
finding, not a date, and scoring treats an unreadable event date as *unknown* (0.40) rather than as
zero distance. Pack **weights** (SPEC §5) are not overridable yet — `ConfidencePolicy.with_weights()`
exists and is tested, but no pack declares weights and none is read, because changing a weight
changes a score. SPEC §12 requires your sign-off before that happens; `gpro pack set` says so in
its own output.

## Schema

`packs/loader.py` is the only reader, and it refuses rather than repairs. Every unknown key is an
error (a misspelled field is data the researcher believes is live), every rule id must exist in
`normalization/names.py`'s registry, and all problems in a file are listed in one message.

Top-level fields:

```yaml
id: es-ES.galicia                    # xx, xx-XX, or xx-XX.region
languages: [gl, es, la]              # two lowercase letters each
record_types:                        # non-empty; tier 1-5
  - { id: parish_baptism, tier: 1, expected_fields: [child_name, birth_date, ...],
      authority: "Diocesan / parroquia", from_year: 1500, to_year: 1900 }
naming: { surname_order: [paternal, maternal], patronymics: true, castilianisation_risk: true }
name_variant_rules: [x_j_g_swap, iberian_phonetics]
paleography_hints: [latin_interrogations]
place_authority: { primary: wikidata, jurisdiction_chain_required: true }
corridors: [es-ES.galicia -> ar.buenos_aires]
providers_free: []
months: { 1: [xaneiro, janeiro], 2: [febrero, febreiro] }
place_levels:
  keywords: { parroquia: parish, partido: department }
  abbreviations: { prov: province }
catalog: []                          # entries carry a label, a level, an optional QID, and parents
```

Validation details worth knowing:

- **Record year windows are checked.** `from_year` after `to_year` is refused, and `civil_birth`
  carrying `from_year: 1871` is Spain's civil-registration cutover encoded as data rather than as
  an `if country == "ES"` branch.
- **A rule id with no implementation fails the pack**, rather than being skipped. A silently
  missing rule quietly moves confidence numbers.
- **Hypocorism groups must have at least two members** and may not overlap: overlapping groups
  assert a transitivity the engine does not apply, so `pepe=josé` and `josé=manuel` would quietly
  make `pepe=manuel`.
- **Catalog entries never invent a Wikidata QID.** An `authority_id` that is not a QID is refused;
  authority data arrives from Wikidata in M3.

## Adding Poland

1. `mkdir packs/pl/poland` and write a `pack.yaml` with `id: pl.poland`.
2. Declare the record types the region keeps, the month spellings its registers use, and the
   jurisdiction words clerks abbreviate.
3. `gpro pack show pl.poland` — the loader validates it against the same schema.
4. `gpro pack set pl.poland --db poland.db`.

No engine code changes. If a needed name rule is not in the registry, that is a code change — and
SPEC §7 says the *choice* of rules is data, so the new rule lands in the registry once and every
pack that wants it names it.
