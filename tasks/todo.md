# Task List — Genealogy Pro v4

Progress source of truth. Full task bodies for the current milestone: [plan.md](plan.md).
Spec: [../SPEC.md](../SPEC.md) · Modules: [../CAPABILITY-MAP.md](../CAPABILITY-MAP.md)

Legend: `[ ]` open · `[x]` done · ⚠ high risk — do early

---

## M0 — Foundation (`domain-model`, `normalization`, `storage-sqlite`)

- [x] **Task 0.1 — Project bootstrap.** `pyproject.toml` (uv, Python pinned 3.12), src layout, stdlib `argparse` CLI with a stub registry, ruff+mypy+pytest+hypothesis config.
  - Accept: `uv sync` clean; `uv run gpro --help` lists commands; all four quality gates pass on the skeleton. **Met** — 11 tests green, ruff/format/mypy clean.
  - Verify: `uv run pytest -q && uv run ruff check src tests && uv run mypy src` · Files: `pyproject.toml`, `.python-version`, `src/genealogy_pro/app/cli.py`, `tests/unit/test_cli.py`, `tests/unit/test_stdio_encoding.py` · Deps: none · Size: S
  - Found while verifying: Windows console defaults to cp1252 and mangled em dashes/accented text, so the CLI now forces UTF-8 on stdout/stderr (`ensure_stream_utf8`). Unstubbed commands exit `3` with the task that will build them — a stub can never look like working software.
- [x] **Task 0.2 — Domain ids, enums, entities.** UUIDv7 generator (3.12 has no `uuid.uuid7()`), status/band/tier/type vocabularies matching SPEC §4–§5 exactly, frozen dataclass entities with required-provenance invariants.
  - Accept: **Met** — ids time-sortable (500-id ordering test) and unique over 20k; band boundaries asserted at 95/85/70/50; entities frozen; construction fails on blank citation / source_id / subject_person_id. 47 tests green, ruff+format+mypy clean.
  - Verify: `uv run pytest tests/unit/domain -q` · Files: `domain/ids.py`, `domain/enums.py`, `domain/entities.py`, `tests/unit/domain/*` · Deps: 0.1 · Size: M
  - Resolved an ambiguity while building it: v3 conflated confidence gradation with adjudication state. `ConfidenceBand` (5 bands, boundaries declared once) is now separate from `ClaimStatus` (`HYPOTHESIS`/`PROVEN`/`REJECTED`), and tree sources map to GEDCOM QUAY 1 rather than v3's 2 — treating user trees as secondary evidence is how unsourced lineages spread. Clarification added to SPEC §5.
- [x] ⚠ **Task 0.3 — Genealogical date grammar.** Parse/format exact, `ABT`/`BEF`/`AFT`/`INT`, `BET…AND`, `FROM`/`TO`, interpreted (`Cal.`), dual dating, `@#DJulian@` escape, Spanish + Polish month names; three-valued comparison.
  - Accept: **Met** — hypothesis proves `parse(format(x)) == x` and stability `parse(format(parse(s))) == parse(s)`; missing day/month stays `None`; comparison is symmetric and never conflicts with itself. 260 tests green, 99% branch on both new modules (gate ≥95%), ruff/format/mypy clean.
  - Verify: `uv run pytest tests/unit/normalization/test_dates.py -q` · Files: `domain/dates.py`, `normalization/dates.py`, matching tests · Deps: 0.2 · Size: M
  - Split beyond the stated file list: value objects (`CalendarDate`, `QualifiedDate`, `DateRange`/`DatePeriod`, `DualDate`, `UnparsedDate`, `compare_dates`) live in `domain/dates.py`; only grammar (parse/format + vocabularies) in `normalization/dates.py`. Reason — per CAPABILITY-MAP, `storage-sqlite` depends on `domain-model` alone, so storage must persist parsed dates without importing the parser.
  - Decisions to keep: no calendar conversion anywhere (Julian vs Gregorian compares as `indeterminate`); approximate qualifiers have *unknown* extent rather than an invented tolerance, so `ABT 1884` vs `ABT 1884` is `indeterminate` and never `CONFLICTING`; numeric dates (`3/1/1900`) and day+month-without-year are refused outright; movable feasts deferred to region packs (Task 1.8); month spellings are data (`MonthVocabulary`, en/es/gl/la/pl/it/fr/de) so packs extend vocabulary without code changes.
  - Found while building: `to_ordinal_range()` first returned the whole month for exact dates, which would have silently blurred every conflict check; `str.isdigit()` accepts glyphs `int()` rejects (`²`) — `_expand_second_year` crashed on `1624/²` instead of reaching the repair report, now guarded by `isascii()` with a regression test; the lone-number-is-year rule shadowed dual-date shorthand (`1624/25` read "25" as AD 25), so shorthand is tried first.
  - Also added: `tests/**/__init__.py` so mirrored basenames (`test_dates.py` in two directories) collect under pytest; `normalization/text.py` (`fold_accents`, `canonical_token`) for Task 0.4 to reuse.
- [x] **Task 0.4 — Name normalisation + variants.** Accent/unicode folding, Galician/Spanish two-surname model, rule registry (generic rules built-in; region rules arrive with packs), local Jaro-Winkler + soundex-style comparison, no new dependencies.
  - Accept: **Met** — corpus of 20 variant pairs scores ≥0.90 and 7 distinct pairs ≤0.80 (measured separation: variants 0.9489–1.0, distinct 0.45–0.725), comparison symmetric on every component, scores byte-identical across repeated runs. 359 tests green, `names.py` at 97% branch (gate ≥95%), ruff/format/mypy clean.
  - Verify: `uv run pytest tests/unit/normalization/test_names.py -q` · Files: `normalization/names.py`, `tests/fixtures/names/*` · Deps: 0.2 · Size: M
  - Decisions to keep: `.structured` is *derived* from `NameForm` (GEDCOM_SLASH / COMMA_INVERTED / FREE_ORDER) rather than stored twice, so an inferred split can never be recorded as a fact the source stated. Surname grouping keeps particles attached (`de la Vega` = one surname) and splits on connectives (`y`, `e`). Comparison is component-wise, order-insensitive and divided by the **smaller** token set, so a dropped maternal surname reads as thin evidence rather than conflict; a component missing on one side returns `None` ("unknown"), never 0. Phonetic folding is an opt-in pack rule (`iberian_phonetics`) instead of a default — `z→s` is right for Galicia and wrong for Poland, so making it universal would have embedded Iberian assumptions in the engine. Rule application order belongs to the engine via `phase` (letter trades before sound folding), so reordering a `pack.yaml` list cannot move a score. Accent/case folding stays universal (`normalization/text.py`); hypocorisms (`Pepe`=José) are language data supplied by packs as equivalence groups and the engine ships none.
  - SPEC §7 edited: the invented rule id `il_y_el` is renamed **`ll_y_swap`** (its meaning was never grounded anywhere in v3 or v4, and shipping an unimplemented id would have failed pack validation), `orthographic_accent_drop` dropped from the pack list because accent folding is universal, and `b_v_swap` + `iberian_phonetics` added. Prose now records registry resolution, opt-in phonetics and engine-owned ordering. **Needs confirmation at the M0 review.**
  - Found while building: `_u_o_confusion` folded the `u` of `qu`, so "Quintela" became "qointela" and stopped matching "Kintela" — phase ordering alone did not fix it, the digraph had to be excluded. A calibration helper with a mistyped comprehension mapped every name to `"uuuuu"`, which raised unrelated-pair scores from 0.45 to 0.97 and looked like success; caught only because the corpus asserts both the high **and** the low side, now pinned by `test_no_rule_collapses_unrelated_surnames_into_one`.
  - Corpus provenance: `tests/fixtures/names/variant_pairs.json` is constructed from attested orthographic/scribal variation, never copied from the user's tree; `unsolvable_by_name_alone` asserts the blind spot (Felipe/Felipa, Caballero/Carballa) as expected behaviour rather than hiding it.
- [ ] **Task 0.5 — Places + jurisdiction chains.** `PlaceCandidate` for unresolved strings, QID validation, `PlaceResolver` port with offline implementation (Wikidata HTTP impl deferred to M3), jurisdiction chain with `contains(place, year)`.
  - Accept: unresolved places are excluded from join operations by construction; containment correct across boundary years including parish-boundary changes.
  - Verify: `uv run pytest tests/unit/normalization/test_places.py -q` · Files: `normalization/places.py`, matching tests · Deps: 0.2 · Size: M
- [ ] **Task 0.6 — Storage engine + migrations.** SQLite/WAL, foreign keys ON, busy timeout, schema-version table, ordered `.sql` migration runner, initial schema for all M0 entities incl. `claim_roles`, `provenance_log`, `jobs`, `meta`.
  - Accept: `gpro db init` creates expected tables; runner is idempotent and records applied versions; FK violations actually raise.
  - Verify: `uv run pytest tests/integration/test_storage_engine.py -q && uv run gpro db init --db <tmp>` · Files: `storage/engine.py`, `storage/migrations/*.sql`, matching test · Deps: 0.2 · Size: M
- [ ] **Task 0.7 — Provenance log + guarded repositories.** Append-only hash-chained `ProvenanceEvent`; repository writes for Person/Source/Evidence/Claim enforcing SPEC §4 integrity rules at this layer; deletes are tombstones.
  - Accept: each forbidden write (orphan evidence, claim without evidence, `PROVEN` without complete path) raises; every mutation appends a valid hash-chain entry; tampering with history is detected.
  - Verify: `uv run pytest tests/integration/test_provenance_invariants.py -q` · Files: `storage/provenance_log.py`, `storage/repositories.py`, matching test · Deps: 0.6 · Size: M
- [ ] **Task 0.8 — GraphStore port + SQLite adapter.** Protocol + recursive-CTE implementation: ancestors/descendants to capped depth, claim-role edge queries, single-call explainability path (claim→evidence→source→provider).
  - Accept: seeded fixture returns correct ancestor sets; depth cap enforced; full provenance path returned in one call for a compliant claim.
  - Verify: `uv run pytest tests/integration/test_graph_store.py -q` · Files: `storage/graph_store.py`, `storage/graph_store_sqlite.py`, matching test · Deps: 0.7 · Size: M
- [ ] **Task 0.9 — FTS5 index + lossless backup/restore.** External-content FTS5 over person names, source titles/citations, evidence text; gzipped JSONL export with manifest + checksums; restore into empty DB.
  - Accept: seeded search returns expected rows; property test — backup→restore is model-identical on generated corpora; checksum mismatch aborts restore.
  - Verify: `uv run pytest tests/integration/test_backup_restore.py -q` · Files: `storage/fts.py`, `storage/backup.py`, matching test · Deps: 0.6 · Size: M
- [ ] **Task 0.10 — M0 checkpoint.** Full gates, coverage report vs SPEC §11 (≥95% branch on `domain/` + `normalization/`), ADRs recorded (`docs/adrs/`), README commands updated to real behaviour.
  - Accept: all four gates green; coverage gate met; ADR-001..003 written; **review with human before M1 starts.**

### Checkpoint — after Task 0.10
- [ ] All tests pass, no skips · [ ] Coverage gate met on deterministic core · [ ] `gpro db init/backup/restore` verified against a real file · [ ] Human review before M1

---

## M1 — First usable app (bodies written at M1 start)

- [ ] **Task 1.1** `evidence/policy.py` — single versioned confidence policy + band derivation (SPEC §5). *Accept: no threshold literal anywhere else in the codebase; policy_version persisted.*
- [ ] **Task 1.2** `evidence/scoring.py` — five deterministic components, closed form, per-component values persisted. *Accept: monotonicity property test; worked example from SPEC §5 reproduced exactly.*
- [ ] **Task 1.3** `evidence/validation.py` + `contradictions.py` — claim validation rules, conflict detection/storage, resolution recommendations preserving alternatives.
- [ ] **Task 1.4** `evidence/projection.py` — derived tree from claims; competing parents rendered as `unresolved_conflict`, never silently resolved. *Accept: determinism under claim-order permutation.*
- [ ] ⚠ **Task 1.5** `gedcom/tokenizer.py` + `parse/` — 5.5.1 tokenizer preserving unknown vendor tags verbatim; repair report; `gpro gedcom inspect`. **Unblocked 2026-10-23** — real export analysed, build against [docs/myheritage-export-profile.md](../docs/myheritage-export-profile.md).
  - Accept (from the observed profile): all 17 vendor tags survive verbatim; `_UID` recorded as `external_ref` so re-import updates instead of duplicating; `_MARNM` → alternate surname + name-variant edge; `OBJE > FILE` https URLs become URL-carrying `MediaObject`; `QUAY` read when present, never inferred; inline `SOUR <text>` becomes a real `Source`; BOM stripped, CRLF preserved; `FILE` scoped to `OBJE` (`HEAD > FILE` is the export banner).
  - Also: **coverage-gap report** — the sample has 31/35 unsourced individuals and zero notes, so import must emit a ranked gap list (no source / no date / no place, cheapest next step per gap).
- [ ] **Task 1.6** `gedcom/serialize/` + round-trip — export incl. 7.0 subset; byte-stability property test import→export→import.
- [ ] **Task 1.7** `capture/manual` intake — hand-entered evidence, media library under `data/media/`, citation capture (incl. user-saved third-party record URLs), lands in review queue.
  - Also carries: end-to-end encoding check — a real subprocess on a cp1252 console must print "Muñoz Wójcik Lefèvre" without error (unit-level wiring is already covered by `tests/unit/test_stdio_encoding.py`).
- [ ] **Task 1.8** `packs/loader.py` + `packs/es-ES/galicia`, `packs/ar` — pack schema validated; engine reads only pack fields.
- [ ] **Task 1.9** `ai/lmstudio.py` preflight + client + token budgeting (default context read from loaded model) + recorded-fixture replay harness. *Accept: app degrades visibly when server is off; forbidden-write guard test passes.*
- [ ] **Task 1.10** `ai/transcription.py` — VLM transcription with per-segment confidence, cancellable, ≤300 s cap.
- [ ] **Task 1.11** `ai/extraction.py` — JSON-schema-constrained entity extraction; citation-token validator rejects text absent from source.
- [ ] **Task 1.12** Review queue vertical slice — FastAPI routes + React screen: proposed evidence in, accept/edit/reject out, into the scored tree.
- [ ] **Task 1.13** Tree view + person page with timeline; edge shows band + evidence count; competing parentage visible.
- [ ] **Task 1.14** Provenance inspector — full chain incl. failed-gate explanation when not proven.
- [ ] **Task 1.15** Contradictions view · **Task 1.16** GEDCOM export UX + lossy-export warnings · **Task 1.17** M1 checkpoint (incl. AI-off verification and 25k-person traversal benchmark).

### Checkpoint — after Task 1.17
- [ ] MyHeritage round-trip verified against the real sample · [ ] Re-import of the same file is a no-op; an updated file updates via `_UID` with zero duplicate people · [ ] Coverage-gap report is the dashboard headline (source coverage, not person count) · [ ] Handwritten note → reviewed evidence works · [ ] LM Studio off: capture/tree/provenance/contradictions/GEDCOM all functional · [ ] Human review before M2

---

## Later milestones (module-level index; expanded when reached)

- [ ] **M2** `privacy-export` (living-person redaction on every export surface, GDPR export, keyring credentials) → `reports` (research report, proof argument, HTML/PDF) + Playwright path capture→review→tree→report
- [ ] **M3** `archive-connectors` with ≥1 free source passing contract tests + documented ToS check → `identity-resolution` merge-candidate queue with review UI (zero auto-merges asserted)
- [ ] **M4** `graphrag-retrieval` (hybrid, token-budgeted, `omitted_evidence` disclosure, refuse-to-answer gate) → `research-planner` (deterministic task plans, gap reports)
- [ ] **M5** `fan-analysis` (witness/godparent clusters, repetition scoring) → `migration-analysis` (Galicia→Argentina corridor, chain migration)
- [ ] **M6** `mcp-server` read-only tools against a real database (+ optional Neo4j/Qdrant adapters, T1/T2 connectors)
