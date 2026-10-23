# Genealogy Pro v4

Local-first, evidence-driven genealogy research app. Every conclusion is derived from cited
sources and traceable through its full provenance chain — claim → evidence → source → provider →
citation → confidence calculation → contradictions → reasoning path.

**AI backend:** [LM Studio](https://lmstudio.ai) via its OpenAI-compatible local API (optional at
runtime — the app is fully functional without it).

## Status

Specification approved · implementation not started.

| Document | Purpose |
|---|---|
| [SPEC.md](SPEC.md) | Authoritative specification: architecture, domain model, confidence policy, commands, structure, style, testing, boundaries |
| [CAPABILITY-MAP.md](CAPABILITY-MAP.md) | Approved module map (18 modules), dependency direction, milestone build order M0–M6 |
| [docs/DESIGN-REVIEW.md](docs/DESIGN-REVIEW.md) | Review of the v3 design and the reason each change was made |

## Design in three lines

- **Evidence-first, never lineage-first.** `Source → Evidence → Claim → Person`. Parent-child links are
  reified claims with role edges, so competing parentage hypotheses coexist instead of overwriting each other.
- **Deterministic adjudication.** Confidence scoring, claim validation and contradiction detection are
  pure functions — identical inputs always produce identical scores. The LLM transcribes, extracts and
  drafts; it can never set a conclusion's status or invent a citation.
- **Nothing is hidden.** Conflicting evidence persists side by side, merges are only ever *proposed* for
  human review, and a conclusion that cannot show its full chain is reported as not proven.

## Quick start (once implemented)

```bash
uv sync                        # backend deps (Python pinned to 3.12 via uv)
uv run gpro db init            # create + migrate data/genealogy.db
uv run gpro ai preflight       # check LM Studio is reachable and report capabilities
uv run gpro serve              # http://127.0.0.1:8765
```

Frontend development: `cd web && npm install && npm run dev`.

## Focus

First research target: **Galicia → Argentina**. Geography is declarative — extending to the rest of
Spain, Poland, Italy or France means adding a region pack under `packs/`, not changing code.
