# Changelog

Numbers here are gate outputs, not adjectives. Every line names what a command proved.

## M1 — first usable app (closed 2026-11-02)

**Added**

- **Provenance chain view.** `gpro chain <claim>` and `GET /api/claims/{id}/chain` return the verdict,
  the witnesses, the media, the filed contradictions, the component arithmetic, the audit trail and
  the missing legs. Not proven comes with the gate condition that failed, in words. No percentage.
- **Contradictions view.** `gpro conflicts` lists what still blocks a conclusion with both sides and
  their documents; `gpro conflicts scan` compares every live conclusion and files what conflicts.
  Severity is `major` (blocks proof) or `minor` (worth a look), never a number.
- **GEDCOM export.** `gpro gedcom export out.ged` builds a 5.5.1 file from the database — deterministic
  down to the bytes, since the writer reads no clock — and names every field the format cannot carry.
  Each record gets an `_UID` registered as an identity key, so re-importing your own export updates
  instead of minting duplicates.
- **Source coverage report.** `gpro coverage`, `GET /api/coverage` and the dashboard all answer the
  same question in the same sentence: who has a source the proof gate can treat as proof, who does
  not, and the cheapest next step for each gap. Counts, never a percentage.
- **Region packs bound to a database.** `gpro pack list|show|set|clear`; the chosen pack id is stored
  in `meta.active_pack` and read by the importer, the person page and scoring. Invalid packs are
  refused whole, with the offending field named. See [docs/packs.md](docs/packs.md).
- **Review queue on all three surfaces.** CLI, FastAPI and the React screen share `review/queue.py`.
  The browser renders what the server decided; it decides nothing.
- **AI bridge preflight.** `gpro ai preflight` probes LM Studio and reports plainly what is missing.
  Capture, tree, provenance, contradictions and GEDCOM all work with no model running.
- **The frontend proves its own first paint.** `dashboard.test.tsx` and `review-queue.test.tsx` assert
  that before the server answers, the screen shows no tree, no gap list, no percentage and no
  Accept/Reject button.
- **Decision records for what M1 decided.** ADR-023 (one seam turns rows into a stored score),
  ADR-024 (a pack is bound to a database, never inferred), ADR-025 (one connection per request,
  SQLite's thread guard lifted for that connection only).

**Fixed**

- **Import was quadratic in a source's extracts.** A 30,000-person corpus exported to 4.5 MB in 2.8 s
  and took 136.9 s to read back — over SPEC §13's 60 s. The dedup key now reads a source's live
  extracts once per import (`_ExtractIndex`); the same file re-imports in 15.9 s with the same
  tie-break and the same scoping, and no migration was needed.
- **A test that could not fail.** `test_packs_import_nothing_below_them` globbed a directory that did
  not exist, so it reported a pass while asserting nothing. The AI boundary test had the same bug.
  Both now name real modules and both pass.
- **`gpro serve` answered 500 on every concurrent request.** FastAPI resolves a sync route's
  dependency on one worker thread and runs the body on another; the request connection was bound to
  the first. `connect(..., same_thread=False)` for request connections, reproduced by
  `tests/integration/test_api_concurrency.py` against real uvicorn.
- **`gpro pack set` on a database that does not exist created one.** A typo in `--db` silently made an
  empty file and bound a pack to it. The command now refuses with the path in the message and leaves
  no file behind; `pack clear` refuses the same way.
- **A pack that failed validation was invisible.** `pack list` reported only valid packs, so an edited
  pack vanished from the registry with no explanation. It is now listed with its error, and
  `pack show` prints every declaration it could read.
- **The layer boundary had no enforcement.** SPEC §12 says `evidence/` may not import `ai/`,
  `providers/`, `app/`, `capture/` or `review/`, and nothing checked it. import-linter would be a new
  dependency (SPEC §12: ask first), so `tests/unit/test_layering.py` enforces it with the standard
  library's `ast` — the forbidden imports, and an acyclic internal import graph.

- **A directory inside a backup archive could read as an empty table.** `tar.extractfile` returns
  `None` for a member that is a directory, and the restore path hashed that nothing and reported zero
  rows. The guard existed twice, and the second copy could never fire because verification runs first;
  it is now one `_member_handle` both passes use, and the refusal is tested.

- **`configure` reached a raw SQLite error before its own check.** `PRAGMA foreign_keys` is ignored
  inside an open transaction, so configuring a connection mid-write died on `PRAGMA synchronous` with
  `Safety level may not be changed inside a transaction` instead of the typed `EngineError`. Foreign
  keys are now set and verified first.

- **A block comment in a migration was executed as a statement.** `sqlite3.complete_statement` calls
  `/* note */;` a finished statement; `_is_comment_only` only stripped `--`, so comment-only
  fragments reached `execute()`. Both comment styles are now stripped.

- **A place written with no enclosing part was checked against nothing.** `_accept_single` guarded the
  enclosing comparison with `len(parsed.labels) > 1`, which left the guard's empty case untested — and
  a bare parish name in a baptismal record is the common case.

- **Capture's transaction guards had no test.** Both `add_evidence` and `add_file` open their own
  `BEGIN IMMEDIATE` and refuse to run inside someone else's — behaviour the ledger had previously
  described as unreachable. Two tests drive the guard directly and prove nothing was written: no
  `provider` row, no `source` row, no conclusion, no media row.

**Measured**

| SPEC §13 target | Measured |
|---|---|
| Scoring recompute < 10 ms | p95 0.0103 ms over 100,000 claims |
| Deterministic read (tree/person ≤ 500 nodes) < 200 ms | p95 38.86 ms |
| FTS5 over 100k rows < 10 ms | inside budget |
| Graph to depth 8 < 400 ms | p95 288.48 ms on the first batch of twenty walks (34,338 edges). Contamination is visible, not averaged: the probe runs up to twelve batches and reports the noisiest, which reached 520 ms while other processes were running |
| Chain retrieval < 200 ms | p95 0.187 ms over 200 chains (max 0.268 ms) |
| 30,000-record import < 60 s | 30,002 records, with repair report |

**Gate at close (`.scratch/g146.txt` / `.scratch/cov146.json`, `.scratch/fe125.txt`):** 2106 backend
tests pass, zero failed; branch coverage meets every SPEC §11 tier measured with coverage.py's
`percent_branches_covered` (domain 99.59, normalization 97.68, evidence/policy 100.00,
evidence/scoring 100.00, gedcom 99.75, storage 95.75, capture 100.00, packs 99.39, app/routes 100.00,
ai 82.46; `providers/*` has no shipped code yet, so it reports `n/a`); overall branch coverage 97.39;
ruff check and format clean; mypy clean across 93 modules; frontend 143 tests in 15 files,
`tsc --noEmit` clean, build clean. SPEC §14 acceptance runs against the shipped binary: 26 items
pass, 1 (VLM transcription) reports itself blocked.

**Gate after the hardening round (`.scratch/g157.txt` / `.scratch/cov157.json`, `.scratch/fe154.txt`,
`.scratch/m1accept23.txt`):** 2176 backend tests pass, zero failed; **every SPEC §11 tier is at
100.00 branch coverage** (domain 492/492, normalization 604/604, evidence/policy 52/52,
evidence/scoring 40/40, gedcom 804/804, storage 796/796, capture 60/60, packs 328/328, app/routes 4/4,
ai 228/228; `providers/*` still `n/a` — no shipped code, no arcs to cover); overall 4748/4748 branch,
99% line; ruff and mypy clean; frontend unchanged at 143 tests in 15 files; acceptance still
26 pass / 1 blocked / 0 failed.

**Deliberately not done:** the handwritten-note → reviewed-evidence checkpoint item needs LM Studio
with a vision model. Pack record-type tiers, name-variant rules and place vocabularies are validated
and reachable but not applied to a score — that is a policy change, and SPEC §12 requires your
sign-off first.

## M0 — foundation (closed 2026-10-25)

- **Added:** domain model with reified parent-child claims and role edges; UUIDv7 ids; date grammar
  with round-trip property tests; Galician/Spanish name variant rules; place normalisation; SQLite
  engine with numbered migrations, FTS5 search and a capped graph traversal port; provenance log with
  guarded repositories that refuse a `PROVEN` claim that cannot pass the §5 gate; contradiction
  rows; tree projection; lossless backup/restore (repeat backups byte-identical, restore verifies the
  whole archive before opening a database, so the only outcomes are "restored" and "untouched").
- **Ratified:** the coverage metric is coverage.py's `percent_branches_covered`, never the blended
  `percent_covered`; `domain/*` joins the top tier. Four M0 decisions became ADRs.
- **Gate at close:** 849 tests, zero skipped; 98% branch coverage overall, every module ≥ 95%;
  human review held 2026-10-25.
