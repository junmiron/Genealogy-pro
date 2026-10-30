# Genealogy Pro v4

Local-first, evidence-driven genealogy research app. Every conclusion is derived from cited
sources and traceable through its full provenance chain — claim → evidence → source → provider →
citation → confidence calculation → contradictions → reasoning path.

**AI backend:** [LM Studio](https://lmstudio.ai) via its OpenAI-compatible local API (optional at
runtime — the app is fully functional without it).

## Status

Specification approved · **M0 foundation complete, M1 in progress** — Tasks 0.1–0.9 and 1.5 delivered
(CLI, domain model, dates, names, places, storage engine + migrations, provenance log + guarded
repositories, graph traversal port, FTS5 search, lossless backup/restore, GEDCOM 5.5.1 inspect and
import with a repair report and coverage-gap preview). Progress ledger: [tasks/todo.md](tasks/todo.md).

| Document | Purpose |
|---|---|
| [SPEC.md](SPEC.md) | Authoritative specification: architecture, domain model, confidence policy, commands, structure, style, testing, boundaries |
| [CAPABILITY-MAP.md](CAPABILITY-MAP.md) | Approved module map (18 modules), dependency direction, milestone build order M0–M6 |
| [docs/adrs/](docs/adrs/) | Architecture decision records — why each contested choice was made and what it costs |
| [docs/DESIGN-REVIEW.md](docs/DESIGN-REVIEW.md) | Review of the v3 design and the reason each change was made |

## Design in three lines

- **Evidence-first, never lineage-first.** `Source → Evidence → Claim → Person`. Parent-child links are
  reified claims with role edges, so competing parentage hypotheses coexist instead of overwriting each other.
- **Deterministic adjudication.** Confidence scoring, claim validation and contradiction detection are
  pure functions — identical inputs always produce identical scores. The LLM transcribes, extracts and
  drafts; it can never set a conclusion's status or invent a citation.
- **Nothing is hidden.** Conflicting evidence persists side by side, merges are only ever *proposed* for
  human review, and a conclusion that cannot show its full chain is reported as not proven.

## Quick start

```bash
uv sync                                  # deps (Python pinned to 3.12 via uv; no runtime deps yet)
uv run pytest -q                         # unit + integration tests
uv run gpro db init                      # create + migrate data/genealogy.db        — implemented
uv run gpro db backup --out backups/     # verified JSONL archive, one .tar.gz       — implemented
uv run gpro db restore --in BACKUP --db NEW.db   # empty target only                — implemented
uv run gpro gedcom inspect tree.ged      # repair report + gap preview, no database — implemented
uv run gpro gedcom import tree.ged       # write the tree (--dry-run to preview)     — implemented
```

`--db` defaults to `data/genealogy.db`. A backup is a `.tar.gz` holding `manifest.json` plus one JSONL
file per table, each with its own sha256; two backups of unchanged data are byte-identical. Restore
verifies the whole archive before it opens a database, then loads in one transaction behind a foreign-key
and audit-chain check — so the only outcomes are "restored" and "untouched".

GEDCOM import writes one transaction: provider, tree source, persons, event and family claims, evidence,
media objects and the place queue. Re-importing the same export is a no-op for every record carrying a
`_UID`; a record without one is duplicated with a `RECORD_WITHOUT_UID` warning rather than guessed at.
`--dry-run` runs the real import and rolls it back, so its counts are what would be written. Exit `0`
means no error findings; exit `4` means the file or database was unusable, or the import aborted or
skipped a record.

Not built yet, and reported as such: `gpro ai preflight` (Task 1.9) and `gpro serve` with the web
workspace (Task 1.12). Unbuilt commands exit `3` and name the task that will build them, so a stub can
never look like working software.

## Focus

First research target: **Galicia → Argentina**. Geography is declarative — extending to the rest of
Spain, Poland, Italy or France means adding a region pack under `packs/`, not changing code.
