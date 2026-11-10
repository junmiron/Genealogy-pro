# ADR-024 — A region pack is bound to the database, never inferred

Status: accepted (Task 1.8/1.17 wiring, SPEC §7, §12).

Code: `src/genealogy_pro/packs/registry.py` (discovery and cached loading),
`src/genealogy_pro/storage/pack_binding.py` (the binding),
`src/genealogy_pro/app/pack_commands.py` (`gpro pack list|show|set|clear`).

## Context

SPEC §7 says a region is data: record kinds, month spellings, jurisdiction words. The loader
validated pack files and the vocabularies were built to be extended by them, but nothing chose a
pack at runtime. "Adding Poland means adding a pack" was therefore a claim with no mechanism, and
the pack's declarations never reached a single read path.

Where the choice lives is the decision. A pack affects how a date string parses, which affects
whether a claim is indexed to a year and whether scoring can compute a distance.

## Decision

**The pack is a property of the database, named explicitly.** Its id goes in the existing `meta`
key/value table under `active_pack`. `gpro pack set <id>` writes it, `gpro pack clear` removes it,
and every read path — import mapping, the person page, scoring's event-to-document distance — asks
`month_vocabulary(conn)`. With no pack bound, the shipped defaults apply.

**Validation happens before the binding, not after.** `pack set` loads and validates the pack and
refuses to store a pack that will not load. If a bound pack's file is later deleted, reads raise
rather than silently falling back: a database that says it reads Galician dates and quietly stops
doing so is worse than one that errors.

**The binding writes no research record.** Choosing a vocabulary is bookkeeping, not a conclusion,
so it is not a `ProvenanceEvent` and not a research row.

## Alternatives considered

- **Infer the pack from the data** — a surname, a provider name, a place string. Rejected: it makes
  behaviour depend on guesses, and the same tree read differently in two places is precisely the
  failure SPEC §13's reproducibility trail exists to prevent. A Galician `parroquia` inferred from
  a surname would apply a vocabulary nobody chose.
- **A pack per record or per source.** Rejected: a person's dates come from several documents, and
  one timeline parsed under several vocabularies is not a timeline.
- **A column on `source` or a new table.** Rejected: SPEC §12 requires approval for a schema change,
  and `meta` already exists for exactly this kind of database-wide setting. No migration was needed.
- **Store the vocabulary itself in `meta`.** Rejected: the pack file is the source of truth, and a
  copy in the database would drift from the file the researcher edited.
- **Re-read the YAML on every score.** Rejected for performance, accepted for freshness: the loader
  caches per (id, directory) per process, so 100,000 scoring calls read one file, and a pack edited
  on disk is picked up by the next run.

## Consequences

- A pack changes what the tool can read. `12 xaneiro 1884` imports as 1884 with `es-ES.galicia`
  bound and becomes an `unparsable_date` finding with nothing bound — same file, same command.
- A pack changes a score only through reading. The same hand-entered fact with the date
  `12 yanvar 1884` scores event-proximity 0.40 (unknown) with no pack and 1.00 (contemporary) with a
  pack that declares the month. That is the documented SPEC §5 rule — unknown is not zero — applied
  to a date the vocabulary could not read.
- A pack does **not** change policy. Record-type tiers are declared, printed by `pack show`, and
  never fed into `ConfidencePolicy`; `ConfidencePolicy.with_weights()` exists and is tested, but no
  pack declares weights and none is read. Overriding a §5 weight changes a conclusion retroactively,
  which SPEC §12 puts behind explicit approval.
- Fields with no consumer yet are named as such in `docs/packs.md`: name-variant rules, hypocorisms,
  place levels, catalog entries, corridors. They are validated and refused if malformed; they are
  not applied.
