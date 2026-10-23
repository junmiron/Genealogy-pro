# Design Review — v3 design scaffold → standalone app (v4)

Reviewed: the external v3 design scaffold — mirrored read-only at [docs/legacy/v3-SPEC.md](legacy/v3-SPEC.md) so every citation below resolves inside this repo (28 files in the original; its `SPEC.md` = 19,013 lines / 168 KB is the only substantive artifact).
Reviewer goal: assess the design as a **standalone local app** with **LM Studio** as the AI backend, and propose concrete improvements before re-specifying.

---

## 1. Verdict up front

The **domain model is excellent**. The **delivery architecture is not buildable as written**, and roughly 60% of the spec describes a different product than the one you now want.

| Area | Assessment |
|---|---|
| Evidence-first domain model | **Keep verbatim.** Best part of the design; genuinely better than most commercial genealogy software. |
| Genealogical methodology (QUAY, GPS proof standard, FAN club, chain migration) | **Keep.** Correct, defensible, and rare to see encoded at all. |
| Discipline rules (never fabricate, never auto-merge, tree data = hypothesis only) | **Keep as hard constraints.** These are the product's integrity guarantee. |
| Delivery architecture (Neo4j + Qdrant + Redis + workers + frontend in Docker Compose) | **Replace.** Cannot run on this machine at all today — no Docker installed. |
| 14-agent multi-agent orchestration (§17) | **Demote.** Agent-skill residue. Most "agents" are ordinary service functions; adjudication must not be an LLM job. |
| `orchestrators/*/SKILL.md`, `fan-club/**/SKILL.md`, stub YAMLs | **Delete or rewrite.** All are 1-line placeholders masquerading as deliverables. |
| Scope (20 sections, 7 connectors, 5 countries, Kraken paleography, DNA) | **Re-phase.** No MVP slice exists; nothing in the spec is usable on day one. |
| LM Studio fit | **Absent/wrong.** Vector dims hardcoded to OpenAI's 1536; no local-server preflight; context budgeting assumes far more than your configured 8,192 tokens. |

---

## 2. What is genuinely strong (do not change)

These are the design decisions worth protecting through every later refactor:

1. **Evidence-first storage, not lineage-first** ([v3:1525](legacy/v3-SPEC.md) — `Source → Evidence → Claim → Person`). Conclusions are *derived*, never primary objects. This is the single most important decision in the document and it is correct.

2. **Reified claims instead of `(Person)-[:CHILD_OF]->(Person)`** ([v3:~2078-2102](legacy/v3-SPEC.md)). A `Claim` node with `-[:CHILD]->` / `-[:PARENT]->` edges, plus `-[:SPOUSE_A]->` / `-[:SPOUSE_B]->` for marriages. This is what makes conflicting parentage hypotheses representable instead of destructive — most tools cannot do this at all.

3. **"Trust but verify"** ([v3:3991](legacy/v3-SPEC.md)). Tree repositories (Geneanet, FamilySearch *Tree*) emit `HYPOTHESIS`, never conclusions; promotion requires civil/parish/archive validation. Correct and disciplined — and it maps cleanly onto the connector-type split already present at [v3:~2700](legacy/v3-SPEC.md).

4. **Never auto-merge** ([v3:~3952-3990](legacy/v3-SPEC.md)). ≥90 → merge *candidate*; 70–89 → manual review; <70 → reject. Human-in-the-loop on identity is the right call.

5. **Contradiction preservation** ([v3:4024-4104](legacy/v3-SPEC.md)). Birth 1884 and birth 1886 both persist with supporting sources, confidence, and reasoning. Nothing is silently overwritten.

6. **Explainability contract** ([v3:4349-4376](legacy/v3-SPEC.md)). If claim → evidence → source → repository → citation → confidence → contradictions → reasoning path cannot all be retrieved, the conclusion is *not* PROVEN. This is a testable invariant — it should become an automated property test, not prose.

7. **Forbidden behaviours list** ([v3:18866](legacy/v3-SPEC.md)). Never invent evidence/sources/citations; never delete provenance; never auto-merge; never hide contradictions.

8. **`manual` as a first-class repository enum value** ([v3:~1717](legacy/v3-SPEC.md)). The spec already anticipates hand-entered evidence — see §4.E for why this becomes the MVP's most important provider.

---

## 3. Blocking problems (must fix before any code)

### A. The delivery stack cannot run on your machine

`SPEC.md` mandates containers `backend, neo4j, qdrant, redis, worker, graphrag, frontend` ([v3:1107-1160](legacy/v3-SPEC.md)) and "the entire platform must be executable locally" via one Docker Compose command.

Measured on this machine: **`docker` is not installed** (`docker`, `docker-compose`: NOT FOUND). Available toolchain is Node 26.8.1, Python 3.14.8, `uv` 0.12.12, Git 2.55.

Consequence: as specified, phase 1 (Neo4j) fails on step one. Three of seven containers exist only to serve a GraphRAG design that has no local-model constraints attached to it.

**Recommendation — local-first storage tier:**

| Spec requires | v4 replaces with | Why |
|---|---|---|
| Neo4j 5 + APOC + GDS | **SQLite (WAL) + recursive CTEs**, behind a `GraphStore` port | Zero-install; provenance model is relational-friendly (claims are nodes, roles are edges); tree/ancestor traversal via recursive CTE is fine at personal-tree scale (10⁴–10⁵ persons). Neo4j becomes an optional adapter later. |
| Qdrant (dim 1536) | **`sqlite-vec`** extension, with numpy brute-force fallback | Vectors live next to the records they describe; no second system to keep in sync. |
| Redis queue + workers | **In-process job table + `anyio` worker pool**, concurrency capped at your LM Studio slot count | Local server is single-slot; a distributed queue would only add failure modes. |
| Full-text search (unspecified) | **SQLite FTS5** | Free with SQLite; gives the lexical half of hybrid retrieval. |

Keep the *ports and adapters* boundary so Neo4j/Qdrant remain a later drop-in — the spec's own "modular monolith with service boundaries" intent ([v3:531](legacy/v3-SPEC.md)) is satisfied by this, more cheaply.

### B. Three mutually contradictory definitions of PROVEN

The same word has four different numeric gates in the same document:

| Location | Gate for `PROVEN` |
|---|---|
| Person Confidence bands ([v3:~1647](legacy/v3-SPEC.md)) | **90–100 = proven** |
| Evidence Engine Confidence Categories ([v3:~4306-4332](legacy/v3-SPEC.md)) | **95–100 = Proven**, 85–94 HighlyLikely |
| Hypothesis Promotion ([v3:~4122-4146](legacy/v3-SPEC.md)) | `confidence >= 85` → **PROVEN** |
| Marriage Claim validation ([v3:~3908-3928](legacy/v3-SPEC.md)) | minimum confidence **90** |

A claim can be simultaneously PROVEN under §Hypothesis Promotion and NOT_PROVEN under the GPS acceptance criteria. Any implementation picks one implicitly — which silently breaks the proof standard the whole product exists to enforce.

**Fix:** one normative `ConfidencePolicy` table, defined once, versioned in the DB, referenced everywhere; band names (`speculative/possible/probable/highly_likely/proven`) derived from it, never hand-written per module. Same treatment for the two weight tables ([v3:~2078 area](legacy/v3-SPEC.md) vs [v3:~3800 area](legacy/v3-SPEC.md)), which agree numerically (30/25/20/15/10) but rename `source_count` → `corroboration_count`, and are given only as *example* lookup tables rather than functions. Sub-scores need closed-form definitions or the engine is not reproducible — and reproducibility is an explicit spec goal ([v3:18912](legacy/v3-SPEC.md)).

### C. LLM/agent boundaries are unsafe as drawn

§17 assigns evidence scoring, identity resolution, contradiction resolution and proof adjudication to 14 cooperating agents ([v3:14782-15402](legacy/v3-SPEC.md)). Two problems:

1. **Determinism.** The spec's own scoring rules are arithmetic (weights, QUAY tiers, thresholds). Routing arithmetic through a local LLM makes results non-reproducible across runs and model reloads — directly violating the reproducibility requirement at [v3:18912](legacy/v3-SPEC.md).
2. **Provenance integrity.** An agent that can both *read* archives and *write* claims is exactly the failure mode the forbidden-behaviours list exists to prevent, and it is the one the spec then permits.

**Fix — a hard two-tier split:**

- **Deterministic core (no LLM):** scoring, claim validation, contradiction detection, identity candidate scoring, date/name normalisation, GEDCOM parse/serialise, graph integrity rules, report *structure*. Pure functions, unit-tested, byte-reproducible.
- **LLM tasks (LM Studio):** handwriting transcription, entity extraction from text, place/date candidate parsing *as suggestions*, narrative proof-argument drafting, research-question decomposition.

And one invariant to enforce in code, not prose: **the LLM layer cannot write `Claim.status`, cannot create a `Source`, and cannot merge persons.** Its output lands in a `proposed_evidence` review queue with model id, prompt hash, and raw response attached; a human (or a deterministic rule) promotes it. This preserves every guarantee of §Evidence Engine while still using the model where models are genuinely good.

### D. LM Studio integration is missing or wrong

Measured from this machine:

| Fact observed | Spec assumption | Impact |
|---|---|---|
| `enableLocalService = false` in `~/.lmstudio/settings.json`; nothing listening on :1234 | Local REST server always available | App must preflight the server and degrade gracefully. |
| `defaultContextLength = 8192` (custom) | "Context Window Priority" lists ([v3:4908](legacy/v3-SPEC.md)) assume a much larger budget | Evidence-package builder must do explicit token budgeting + truncation, sized to the *loaded* model. |
| `jinaai/jina-embeddings-v4-text-retrieval-GGUF` downloaded | `vector dimensions: default 1536` ([v3:~1185-1207](legacy/v3-SPEC.md), repeated at ~4727 and ~17490) | 1536 is OpenAI `text-embedding-3-small`. jina-v4 is Matryoshka (up to 2048). Dimension must be config + recorded in index metadata, with a re-index migration when the model changes. |
| Vision-capable GGUFs present **with `mmproj` files**: Qwen3.8-27B, gemma-4-12B-it-QAT, Nemotron-3.5-Bolt-74B, vllm-d3 | OCR = Kraken + Tesseract; vision models listed as "Future" ([v3:5553-5612](legacy/v3-SPEC.md)) | Local VLM transcription of handwritten parish/civil records should be the **primary** path. Training Kraken models for Spanish/Polish paleography is a research project; you already have capable multilingual vision models locally. |
| Single local model slot | Worker system assumes broad parallelism ([v3:1076-1106](legacy/v3-SPEC.md)) | LLM calls need `max_concurrency = 1` per loaded model, a queue, and long-timeout handling; embedding batches must not interleave with chat. |

**Also required:** an explicit **AI-optional principle**. Because every integrity guarantee in §Evidence Engine is deterministic, the app must remain fully usable — capture, score, tree, GEDCOM, reports — with LM Studio switched off. The model is an accelerator that saves typing, not a dependency for correctness. This single decision removes most of the risk from local-model variance and makes the whole thing testable offline in CI against recorded fixtures.

### E. Archive reality vs. seven connectors

The spec treats all seven repositories as equivalent MCP services with uniform tools ([v3:2641-3050](legacy/v3-SPEC.md)). In practice they differ radically in access, terms and stability — and I could **not verify current API terms from this session** (no web access here), so each needs a ToS/API check before you commit to it.

What is structurally true regardless: the spec forbids bypassing authentication protections ([v3:197-208](legacy/v3-SPEC.md)), and several of these repositories have no public programmatic search at all. A design where "the rest of the platform MUST NEVER directly query archives" but four connectors cannot legally function has no working path to evidence.

**Fix — tier every provider by access mechanism, and build in this order:**

| Tier | Mechanism | Examples | Build when |
|---|---|---|---|
| **T0 manual capture** | User supplies citation + image/PDF/transcript; app normalises and scores | `manual`, `gedcom_import`, `file_drop` | **MVP — first thing built.** Always available, ToS-clean, highest-quality evidence (you photographed the record). |
| **T1 documented API + credentials** | Official API with key/OAuth, rate-limited, cached | FamilySearch Family Search API; Szukaj w Archiwach (documented REST API) — *verify both* | Phase 2, each behind config; app works without them. |
| **T2 HTML retrieval** | Scraping where terms permit, robots-respecting, marked `experimental` | Geneteka indexes, Geneanet | Only after a per-site ToS review; results are hypotheses by rule anyway. |

Every provider implements the same small interface (`capabilities`, `search`, `fetch`, `rate_limit`) and emits the spec's common evidence object with mandatory provenance ([v3:~2810-2860](legacy/v3-SPEC.md)) — that contract is good and should be kept as-is. What changes is that **T0 carries v1**, so the product delivers value on day one instead of after seven integrations.

### F. The scaffold is stubs presented as deliverables

Every file outside `SPEC.md` is a placeholder: 26 files under 200 bytes, e.g. `orchestrators/genealogy-master-agent/SKILL.md` = "Master workflow specification"; `schemas/relationship_analysis.json` = `{"type":"object"}`; `api/openapi.yaml` declares two paths with no request/response schemas; `ARCHITECTURE.md` is one sentence. `graph/neo4j-schema/migrations/005_provenance_model.cypher` contains only a comment, and migrations 003/004 do not exist (numbering gap).

This matters because the spec's "Repository Deliverables" list ([v3:415](legacy/v3-SPEC.md) — and again, differently, at [v3:18336](legacy/v3-SPEC.md)) matches neither the actual folder nor each other. An agent told to "strictly follow the structure defined here" ([v3:481](legacy/v3-SPEC.md)) will be guessing.

**Fix:** one authoritative layout, generated from what actually gets built; delete the stub tree so nothing implies a deliverable that has no content.

---

## 4. Substantive gaps (missing requirements, not just wrong ones)

1. **Living-person privacy — entirely absent.** Zero hits for "living", "redact", or "GDPR" in 19,013 lines; the only privacy text is inside the DNA section ([v3:16633](legacy/v3-SPEC.md)). For an EU-based genealogy app this is a first-order requirement: living individuals (no death event, or birth within ~100 years) must be identifiable internally but redactable in every export — GEDCOM, PDF, and shared links. Needs its own module, not a footnote.

2. **Genealogical date handling — absent.** No `ABT`/`BEF`/`AFT`/`INT`/`FROM`/`TO`, no GEDCOM date grammar, no calendar escape (`@#DJulian`). Dates are the #1 practical defect source in genealogy software and they poison every downstream feature that uses `event_proximity` scoring. Requires a dedicated parser + comparator supporting approximate, ranged, interpreted and dual-dated values, with uncertainty preserved end-to-end (consistent with [v3:4266-4290](legacy/v3-SPEC.md), which mandates preserving `[?]`/`[unclear]` in text but says nothing about dates).

3. **Place normalisation has no authority.** `Place` nodes carry latitude/longitude ([v3:~1938](legacy/v3-SPEC.md)) with no source of truth, yet FAN neighbour analysis and migration route inference both depend on places being *the same place*. Recommend GeoNames (or WikiData/P:1529) identifiers plus a historical-jurisdiction chain, because parish boundaries move and modern lookups silently mis-join records.

4. **No derived-projection layer.** The tree view must render from claims ([v3:~2078](legacy/v3-SPEC.md)), but nothing specifies how a displayable tree is materialised from competing `parent_child` claims, or which claim wins when two are both `PROVEN`. Needs an explicit projection rule (highest confidence; ties surfaced as unresolved, never silently broken) plus caching.

5. **No database-level backup/restore.** Only GEDCOM export and prose "Backup Tested" ([v3:18761](legacy/v3-SPEC.md)). GEDCOM is lossy for this model — it cannot carry claims, hypotheses, contradictions or QUAY provenance. A local-first app holding irreplaceable research needs a lossless JSONL/SQLite backup + restore, and that round-trip must be tested.

6. **No authentication model appropriate to a standalone app.** "Authentication" is listed as a backend responsibility ([v3:~601-642](legacy/v3-SPEC.md)) with no users, sessions or threat model defined; Vault is suggested for secrets. For a single-user local tool: bind to `127.0.0.1`, no auth layer, and an OS-keyring-backed store for connector credentials (which also satisfies "no clear-text archival credentials" at [v3:197-208](legacy/v3-SPEC.md)).

7. **Coverage targets are unaffordable and misdirected.** 90% on api/graph/evidence/mcp/ocr ([v3:1322-1356](legacy/v3-SPEC.md), restated at [v3:18686](legacy/v3-SPEC.md)) spends effort on connector plumbing while leaving the risky parts unspecified. Replace with risk-weighted gates: **≥95% branch coverage on date parsing, name normalisation, confidence policy and GEDCOM round-trip**; connectors contract-tested against recorded fixtures; LLM adapters tested against a stubbed server (never a live model in CI).

8. **Duplicated/contradictory headings.** `# GraphRAG Specification` appears twice back-to-back ([v3:4390](legacy/v3-SPEC.md) and [v3:4443](legacy/v3-SPEC.md)); "Repository Deliverables" and "Performance Targets" each appear twice with differing content. Section 18 (DNA, ~1,000 lines) has no connector, no ingestion path, and a required review trigger — it is a spec for a feature the platform cannot yet use. Defer to post-v1.

---

## 5. Preserving the agent-skill origin without being one

The `orchestrators/` + `SKILL.md` layout ([v3:14782+](legacy/v3-SPEC.md)) is what an *agent skill* looks like; you now have a standalone app. Rather than discard that lineage, invert it:

- **The app owns orchestration.** Research planning is a deterministic state machine over tasks and evidence gaps — auditable, resumable, cheap. Not 14 cooperating model calls.
- **The app exposes itself as an MCP *server*.** Read-only tools (`search_person`, `get_claim_provenance`, `explain_conclusion`, `list_evidence_gaps`) let LM Studio/Bionic drive the graph from ordinary chat. You keep the original "an agent can do genealogy from chat" capability, gain a stable public contract for it, and lose nothing when working outside the app.
- **Write operations stay in-app.** MCP tools are read-only by default; capture/adjudication require the UI's review queue. This is the same asymmetry the spec already applies to tree repositories — hypotheses in, conclusions only after human adjudication.

---

## 6. Proposed v4 shape (summary)

| Dimension | v3 as written | v4 proposal |
|---|---|---|
| Form factor | Docker Compose, 7 containers | Local app: FastAPI + React/Vite, one command, `127.0.0.1` only |
| Graph store | Neo4j 5 + APOC + GDS | SQLite/WAL + recursive CTEs behind a `GraphStore` port (Neo4j adapter optional) |
| Vectors | Qdrant, dim 1536 | `sqlite-vec`, dimension from configured LM Studio embedder, recorded in index metadata |
| Jobs | Redis + worker fleet | In-process job table, LLM concurrency = 1 per model slot |
| AI backend | Unspecified / OpenAI dims | LM Studio OpenAI-compatible API (`/v1/chat/completions`, `/v1/embeddings`, vision via `mmproj`), preflighted, **optional at runtime** |
| OCR | Kraken + Tesseract; VLM "future" | Local VLM primary (Qwen/Gemma vision); Tesseract as fallback/grounding |
| Adjudication | Multi-agent LLM | Deterministic engine; LLM proposes, never concludes |
| Archives | 7 uniform MCP connectors | Tiered providers; **T0 manual/file capture carries v1**; API connectors behind config |
| MVP value | After phase 12 | Import a GEDCOM + photograph records → scored evidence tree, contradictions surfaced, cited report, clean GEDCOM export |
| Coverage | Blanket 90% | Risk-weighted; ≥95% on date/name/confidence/GEDCOM |

Full module boundaries and build order: see [CAPABILITY-MAP.md](../CAPABILITY-MAP.md).

---

## 7. Severity summary

**Blockers (fix before code):** A (stack unrunnable), B (contradictory PROVEN gates), C (LLM boundary unsafe), D (LM Studio fit), E (no viable evidence path without T0 capture).

**Must-fix in v1:** privacy/living-person redaction, date grammar, place authority, derived-tree projection, lossless backup, risk-weighted coverage.

**Defer past v1:** DNA (§18), Kraken paleography training, Kubernetes/CI-CD fleet concerns, multi-user teams/work queues, Neo4j/Qdrant adapters, scraping connectors (T2).

**Delete now:** the stub tree (`orchestrators/`, `*/SKILL.md`, empty schemas/YAMLs) and the duplicated deliverables sections.
