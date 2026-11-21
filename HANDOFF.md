# Genealogy Pro — Handoff Document

**Date:** 2026-11-20  
**Repo:** `D:\Code\Genealogy-pro` (branch `main`, HEAD `f722e26`)  
**Last gate:** `.scratch/g221.txt` — 662.5 s — GREEN, gate_exit=0

---

## 1. What is done

### Milestones shipped (committed)

| Commit | Milestone | Summary |
|---|---|---|
| `8d76dea` | M4 | GraphRAG hybrid retrieval (FTS5 + CPU embeddings, token budget, refuse-to-answer) + deterministic research planner |
| `893a743` | Phase 0 | Retracted false M3 gate claim (464.6 s, no artifact); retro + plan |
| `bdf00f3` | Phase 1 | Gate claims machine-checkable: `check_gate_claims.py` + run records + tests |
| `363f91c` | Phase 2 (partial) | Vision timeout fix + perf margin fix (worst-batch metric, ORDER BY → Python sort) |
| `ec99a94` | Phase 2 (rest) | Platform-aware binary resolver, SPEC §11 coverage floors, CI acceptance, duplicate test removal |
| `cdf69cb` | Docs | Marked unverifiable gate figures as `unverified:` |
| `c46bb21` | Phase 3 | Browser tier owns interactive truth: Playwright multi-button test + vitest source-scan guard |
| `bdcdeeb` | M5 (fan) | Associate extraction, repetition scoring, ego networks, community detection |
| `6e9becb` | ADR-035 | M5 design document |
| `a31f59c` | M5 (migration) | Corridor reconstruction, chain-migration clusters, timelines, manifest parsing |
| `f722e26` | M5 (mcp) | Read-only MCP server (search, tree, evidence, explain) over stdio |

### Key systems

- **CLI:** `uv run gpro <command>` — db, gedcom, tree, search, ai, retrieval, fan, migration, serve, coverage, conflicts, reports, export, erase
- **Web UI:** React SPA in `web/`, served by `gpro serve` from `web/dist/`
- **MCP server:** `uv run python -m genealogy_pro.mcp --db <path>` (stdio JSON-RPC)
- **AI backends:** Strata (default port 47831) or LM Studio (1234). Optional — app works without either.
- **Database:** SQLite at `data/genealogy.db` (empty — no GEDCOM imported yet)

### Gate status

- **Last full gate:** `.scratch/g221.txt` — 662.5 s — GREEN, gate_exit=0
- 2663 backend tests, 41/41 + 22/22 + 17/17 acceptance, 6 browser paths
- Citation stage: 0 unsupported, 0 unconfirmed detail, 14 unverified lines
- All SPEC §11 tiers pass (identity 96.3%, fan 100%, migration 100%, mcp 95%, retrieval/planner 96.1%)

### Packages

| Package | Purpose | Coverage |
|---|---|---|
| `fan/` | Associate extraction, scoring, ego networks, communities | 100% (32/32) |
| `migration/` | Corridor, clusters, timelines, manifest parsing | 100% (12/12) |
| `mcp/` | Read-only MCP server (search, tree, evidence, explain) | 95% (15/16) |
| `retrieval/` | Hybrid search, token budget, refuse-to-answer | 95.1% |
| `planner/` | Deterministic research planner, gap detection | 100% |
| `identity/` | Merge candidates, queue, scoring | 96.3% |

---

## 2. What is not done / open

### Unapproved work
- **Phase 3** — done (commit `c46bb21`)
- **M5** — done (commits `bdcdeeb`, `a31f59c`, `f722e26`)
- **M6** — core (MCP server) done; optional Neo4j/Qdrant adapters and T1/T2 connectors remain (external deps, ToS review needed)

### Known issues
- **Traversal test flakiness:** `test_a_25k_person_graph_traversal_stays_inside_spec_13_s_budget` reports worst-of-12 batch p95. Passes in isolation (~115-140s) but can fail under load. User approved "leave 400 ms bar, accept red on this box."
- **Database is empty:** No GEDCOM has been imported. `data/genealogy.db` has 0 sources, 0 persons.

### Deferred past v1 (per SPEC/CAPABILITY-MAP)
- DNA analysis, Kraken paleography, multi-user teams, Kubernetes/CI-CD fleet work, paid archive APIs.

---

## 3. How to run

```bash
uv sync                                    # install deps
uv run pytest                              # unit + integration tests
uv run python scripts/gate.py --full --frontend --browser --acceptance  # full gate (~15 min)
uv run gpro db init                        # create database
uv run gpro serve                          # web UI at :8000
uv run python -m genealogy_pro.mcp --db data/genealogy.db  # MCP server
```

### Conventions
- Commits need `-c user.name="Genealogy Pro" -c user.email="local@localhost"`
- `.scratch/` is gitignored; gate logs go there as `gNNN.txt`
- Static stage: `mypy src scripts` + ruff over `src tests scripts`
- Gate citation rule: every verdict+timing in `tasks/todo.md` and `CHANGELOG.md` must cite a surviving artifact
- `unverified:` waives one figure; the checker is the gate's last stage

### Key files
- `SPEC.md` — authoritative specification
- `CAPABILITY-MAP.md` — module map, milestone build order
- `tasks/todo.md` — progress ledger
- `tasks/plan-gate-trust-2026-11-19.md` — gate trust plan (Phases 0-3)
- `docs/adrs/` — 35 ADRs
- `scripts/gate.py` — the gate (TIERS, SLICES, STAGES, write_record, check_gate_claims)
- `scripts/check_gate_claims.py` — citation checker
- `tests/unit/test_layering.py` — layer boundary enforcement

---

## 4. What the next agent should know

1. **Start with `tasks/todo.md`** — it's the progress ledger. Read the latest checkpoint.
2. **Run the narrowest gate first**, then the full gate before closing any item.
3. **Never amend/rebase** commits carrying false claims (Phase 0 decision). Use follow-up commits.
4. **A run cannot cite itself** — the citation stage reads the ledger before the run's log has a verdict.
5. **`unverified:` waives one figure** — use it for numbers you cannot reproduce.
6. **The database is empty** — the user needs to import a GEDCOM file to populate it.
7. **M6 optional items** (Neo4j/Qdrant, T1/T2 connectors) require separate ADRs and approval.
8. **Memory and skills** are in Hermes profiles, not the repo. The `genealogy-pro-development` skill has gate procedures.
