# Proposal: retire the legacy spec monolith

## Why

Seven backfill batches moved every behavior in `SPEC.md` into nineteen capability specs, and
`CAPABILITY-MAP.md`'s module table is now the spec list itself. The two root documents are
temporary exceptions in `AGENTS.md` and in `scripts/check_workspace.py`; leaving them is a second
place where behavior is written down, which is exactly what the workspace policy forbids.

## What Changes

- Move the living project context (objective, non-goals, architecture decisions, module map,
  layering rules) into `openspec/config.yaml` `context:`.
- Delete `SPEC.md` and `CAPABILITY-MAP.md` from the repository root.
- Remove their temporary-exception entries from `AGENTS.md` section 5 and from
  `scripts/check_workspace.py`'s root allowlist.
- Repoint `README.md`'s document table at `openspec/specs/` and drop the dead links.
- No code, schema or behavior change.

## Coverage checklist — every SPEC section has a home

| SPEC section | Home |
|---|---|
| §1 Objective | `openspec/config.yaml` context; each capability's Purpose |
| §2 Non-goals | `openspec/config.yaml` context |
| §3 Architecture decisions | `openspec/config.yaml` context; `docs/adrs/`; requirements in the capability they constrain |
| §4 Domain model | `domain-model`, `normalization`, `storage-sqlite` |
| §4 Import identity and vendor data | `gedcom` |
| §4 Privacy fields | `privacy-export` |
| §5 Bands, scoring, proof gate, witnesses | `evidence-engine` |
| §5 Identity merge bands and signal weights | `identity-resolution` |
| §5 Transcription review bands | `transcription-extraction` |
| §6 AI backend contract | `model-bridge`, `transcription-extraction`, `graphrag-retrieval` |
| §7 Region packs | `region-packs`, `archive-connectors` |
| §8 Commands | the discovery and read capabilities; each command acts through the capability it names |
| §9 Project structure | `openspec/config.yaml` context; directory `README.md` contracts |
| §10 Code style | `ruff`/`mypy` configuration; `AGENTS.md` |
| §11 Testing strategy | `AGENTS.md` section 8; `scripts/gate.py` |
| §12 Boundaries | `AGENTS.md`; invariants inside the capability each protects |
| §13 Performance targets | `storage-sqlite`, `gedcom`, `app-shell-ui`, `graphrag-retrieval`, `transcription-extraction`, `evidence-engine` |
| §14 Milestone acceptance | `CHANGELOG.md` (claim source, wired in the ledger-retirement change) |
| §15 Open questions | Answered or obsolete; dropped |

## Impact

- Affected specs: none change.
- Affected files: `SPEC.md`, `CAPABILITY-MAP.md` (deleted), `README.md`, `AGENTS.md`,
  `scripts/check_workspace.py`, `openspec/config.yaml`.
- Code and test docstrings that cite `SPEC §N` or `CAPABILITY-MAP` are historical references
  from here on; they name ideas that now live in the specs, and are not rewritten in this change.
