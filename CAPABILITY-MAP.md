# Capability Map — Genealogy Pro v4

**Status: APPROVED 2026-10-23** (with amendments below). Module ids are kebab-case, chosen once, never renamed.
Supersedes the v3 phase list in `docs/legacy/v3-SPEC.md`. Canonical project spec: [SPEC.md](SPEC.md).

## Approved decisions

| # | Decision | Source |
|---|---|---|
| 1 | Repo at `D:/Code/Genealogy-pro`; v3 folder left untouched | User |
| 2 | Frontend **Vite + React + TypeScript** (no Next.js — no server deployment) | User |
| 3 | First research target **Galicia → Argentina**; architecture must extend to all Spain, Poland, Italy, France via **region packs**, not code changes | User |
| 4 | **No paid/credentialed archive APIs in v1.** Free/open sources only. MyHeritage integration is **GEDCOM round-trip + user-captured citations** — no authenticated scraping (ToS + account risk; also forbidden by v3 §Out Of Scope) | User |
| 5 | **VLM transcription moves into M1** — the user has handwritten notes and documents to digitise | User |
| 6 | Local-first: SQLite/WAL + FTS5 + `sqlite-vec`; Neo4j/Qdrant are optional later adapters behind M0 ports | Review §3.A |
| 7 | LM Studio is an **accelerator, not a dependency**; app fully functional with the local server off | Review §3.D |
| 8 | **Deterministic adjudication.** LLM proposes into a review queue; only deterministic code or a human sets `Claim.status` | Review §3.C |
| 9 | **One** versioned confidence policy, replacing v3's four conflicting PROVEN gates | Review §3.B |

---

## Modules

| id | Responsibility | Depends on | Milestone |
|---|---|---|---|
| `domain-model` | Canonical entities (Person, Source, Evidence, Claim, Event, Place, Associate, Migration, NameVariant, Hypothesis, Contradiction, ResearchQuestion/Task), immutable ids, invariants, `GraphStore` port | — | M0 |
| `normalization` | Genealogical date grammar (`ABT/BEF/AFT/INT/FROM/TO`, calendar escapes), name variants + phonetic/fuzzy comparison, place authority (Wikidata/QID) + jurisdiction chains | `domain-model` | M0 |
| `storage-sqlite` | SQLite/WAL system of record, migrations, append-only provenance log, recursive-CTE traversal, FTS5, lossless JSONL backup/restore | `domain-model` | M0 |
| `evidence-engine` | **Deterministic.** QUAY/tier mapping, single confidence policy, independence/corroboration/event-proximity scoring, claim validation, contradiction detection, proof-standard gate, derived-tree projection | `domain-model`, `normalization`, `storage-sqlite` | M1 |
| `gedcom` | Import/export/repair/validate 5.5.1 + 7.0, **lossless preservation of unknown vendor tags**, round-trip integrity, dedup candidates, lossy-export warnings where GEDCOM cannot carry claims | `evidence-engine`, `normalization`, `storage-sqlite`¹ | M1 |
| `capture-manual` | T0 provider: hand-entered and file-drop evidence (image/PDF/note) with citation, repository, media links → review queue | `storage-sqlite`, `evidence-engine` | M1 |
| `region-packs` | Declarative per-region packs: record-type catalogue, source-tier defaults, civil/parish cutover dates, naming + surname-order conventions, name-variant rules, language set, paleography hints, corridors. Adding Poland = adding a pack, not editing code — the contract, and the list of fields the engine actually reads today, is [docs/packs.md](docs/packs.md) | `domain-model`, `normalization` | M1 (`es-ES/galicia`, `ar`) |
| `model-bridge` | One OpenAI-compatible client behind a backend registry (LM Studio and Strata): preflight capability probe, chat, vision proved by asking the model to look, embeddings, JSON-schema-constrained outputs, token budgeting, cancellation. **Cannot write claim status.** | `domain-model` | M1 |
| `transcription-extraction` | VLM/OCR transcription with confidence spans → proposed evidence; entity extraction (persons/places/dates/relationships/witnesses); human review queue; handwritten-note support; a proof argument drafted from the deterministic chain and refused whole if it cites anything the package never supplied | `model-bridge`, `normalization`, `capture-manual`, `region-packs`, `evidence-engine` | M1 |
| `privacy-export` | Living-person detection with the verdict's author attached, AD-13 redaction on every export surface, GDPR Art. 15 subject access and Art. 17 erasure as audited retirement; the OS-keyring credential store is M3 | `storage-sqlite`, `gedcom` | M2 shipped, M3 keyring |
| `reports` | Research report and proof argument, printed from the chain the engine already computed; HTML with print CSS, PDF by the browser (ADR-033). Timeline, migration and FAN reports arrive with M5 | `evidence-engine`, `evidence-chain` | M2 (shipped) |
| `app-shell-ui` | FastAPI host + Vite/React workspace: dashboard, tree, person + timeline, capture, evidence inbox/review queue, contradictions, model-server status panel, source viewer with transcript overlay, graph explorer, reports — what exists today (routes, connection handling, the no-decision-in-the-browser rule) is [docs/ui.md](docs/ui.md) | most modules; grows one vertical slice per milestone | M1+ |
| `archive-connectors` | Provider interface (`capabilities`/`search`/`fetch`/`rate_limit`), one ToS-reviewed free Open Archives adapter, recorded contract fixtures, rate limiting/cache, CLI and API discovery. No claims or people are created by a connector. | `domain-model`, `storage-sqlite`, `region-packs` | M3 (delivered) |
| `identity-resolution` | Deterministic SPEC §5 signal weighting and score bands, source-backed candidate queue, human review UI/API/CLI, append-only decision provenance. Confirming a match records a decision but does not mutate/merge Person rows; auto-merges are forbidden. | `evidence-engine`, `archive-connectors` | M3 (delivered; split/undo and cross-repository automation remain future work) |
| `graphrag-retrieval` | Hybrid retrieval (FTS5 + vectors) inside a token budget sized to the loaded model, evidence-package builder, cited answers, refuse-to-answer gate | `model-bridge`, `evidence-engine` | M4 |
| `research-planner` | Research questions → deterministic task plans, gap detection, priority, budgets, dead-end detection + recovery, resumable sessions | `archive-connectors`, `graphrag-retrieval` | M4 |
| `fan-analysis` | Associates (witness/godparent/neighbour/travel companion), repetition scoring, ego networks, community detection, FAN-derived hypotheses | `identity-resolution` | M5 |
| `migration-analysis` | Galicia→Argentina corridor first: routes, passenger manifests, departure/arrival/settlement inference, chain-migration clusters, migration timelines | `identity-resolution`, `fan-analysis` | M5 |
| `mcp-server` | Read-only MCP tools exposing the graph to LM Studio/Bionic (`search_person`, `get_claim_provenance`, `explain_conclusion`, `list_evidence_gaps`) — preserves the agent-skill origin as a stable contract | `graphrag-retrieval`, `reports` | M6 |

¹ Amended 2026-10-26 (Task 1.5): the importer writes through the guarded repositories — SPEC §4 puts every integrity rule there so no caller can bypass it, and an import that wrote rows directly would be a second, unguarded door into the same tables. The edge is real and necessary; recorded here rather than discovered later in review.

**Cycles:** none. `evidence-engine` must never import from any AI or connector module; enforced by an import-linter rule, because that boundary is what makes conclusions reproducible.

---

## Build order — every milestone ships something usable

```
M0  domain-model → normalization → storage-sqlite                    (foundation)
M1  evidence-engine → gedcom → capture-manual → region-packs
    → model-bridge → transcription-extraction → app-shell-ui(v0.1) ← FIRST USABLE APP
M2  privacy-export → reports                                          (deliverables + safe sharing)
M3  archive-connectors(free sources) → identity-resolution            (automated discovery begins)
M4  graphrag-retrieval → research-planner                             ("ask questions" mode)
M5  fan-analysis → migration-analysis                                 (specialist methodology)
M6  mcp-server (+ optional Neo4j/Qdrant adapters, T1/T2 connectors)
```

Deferred past v1: DNA (§18 of v3), Kraken paleography model training, multi-user teams/work queues, Kubernetes/CI-CD fleet work, paid archive APIs.

**M1 in one sentence:** import your MyHeritage GEDCOM without damaging it, photograph or scan a handwritten note, have the local vision model transcribe and propose structured evidence, review-and-accept it into an evidence-scored tree that shows contradictions instead of hiding them, and export a clean GEDCOM back — with LM Studio switched off still working as a full evidence manager.

**M1 status (2026-11-10, re-measured at Task 1.23):** every module in the M1 row is shipped and gated — 2330 backend tests, 158 frontend tests, **100.00 branch coverage in every SPEC §11 tier** (`providers/*` reports `n/a`: no shipped code, no arcs to cover), SPEC §13 budgets pinned as tests, SPEC §12's `evidence/` import boundary enforced by a standard-library AST test, and SPEC §14's acceptance list run against the shipped binary (**41 verified, 0 blocked, 0 failed**). The item that was blocked on a vision model is closed: `model-bridge` now fronts two local servers (LM Studio and Strata) behind one registry, and `transcription-extraction` has been run end to end on a real archival page with a real vision model, its exchanges recorded as the fixtures SPEC §11 requires; the pack fields that would change *policy* (record-type tiers, name-variant rules, place vocabularies) are validated and printed but deliberately not applied to a score until you approve the change (SPEC §12). The contract for what a pack may declare and what the engine reads today is [docs/packs.md](docs/packs.md).

**M2 status (2026-11-11):** `privacy-export` and `reports` are shipped and gated. Closing gate `.scratch/g203.txt` (472.7s, GREEN): 2480 backend tests, 2694/2694 branches (100.00%) and 100.00% lines; frontend 18 files / 166 tests; 4 Playwright paths in real Chromium against real uvicorn over a real SQLite file; acceptance 41/41 (M1) and 22/22 (M2), 0 failed. `privacy/` and `reports/` joined the 95% branch tier at 52/52. Two things are deliberately *not* shipped: the OS-keyring credential store (nothing stores a secret yet, so it waits for the M3 connectors) and any pack-driven change to the §5 score (a policy change, and SPEC §12 requires your sign-off).

