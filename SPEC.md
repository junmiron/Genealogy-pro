# SPEC — Genealogy Pro v4

**Version:** 4.0 · **Status:** For approval (Phase 1 gate) · **Date:** 2026-10-23
**Repo:** `D:/Code/Genealogy-pro` · **Module index:** [CAPABILITY-MAP.md](CAPABILITY-MAP.md) · **Rationale for every change from v3:** [docs/DESIGN-REVIEW.md](docs/DESIGN-REVIEW.md)

This spec supersedes `docs/legacy/v3-SPEC.md` (19,013 lines). That document's domain model and methodology are carried forward essentially unchanged; its delivery architecture, agent orchestration, infrastructure requirements and confidence thresholds are replaced. Where this spec is silent, v3 is **not** authoritative — ask.

---

## 1. Objective

Build a **local-first desktop-style web application** for evidence-driven genealogical research, in which every conclusion is derived from cited sources and can be traced back through its full provenance chain.

The user is a solo researcher (you) reconstructing **Galician → Argentine** family lines, with existing work already on MyHeritage that must be imported without loss. The system must extend to the rest of Spain, Poland, Italy and France by adding declarative *region packs* rather than changing code.

### User stories

1. I import my MyHeritage GEDCOM and every person, family, note, source citation and media reference survives — including vendor tags the app does not understand.
2. I photograph a handwritten note or parish record; the local vision model transcribes it with per-region confidence; I review the transcription and accept/reject each extracted fact before anything becomes evidence.
3. I type an ancestor's name, approximate birth year and place; the app shows candidate records from free sources (M3+) and lets me attach manually captured evidence immediately (M1).
4. I see a family tree where every parent-child edge carries a confidence band and an evidence count, and where **competing parentage is displayed as unresolved rather than silently resolved**.
5. I click any conclusion and get: claim → evidence → source → repository → citation → confidence calculation → contradictions → reasoning path. If any link is missing, the UI must say *not proven*.
6. I generate a research report and a GPS-style proof argument, printable to PDF/HTML.
7. I export GEDCOM back to MyHeritage without losing data on round-trip.
8. With the model server not running, every non-AI feature still works.

### What success looks like

A researcher can begin with *name + approximate date + approximate place*, and end with an evidence-based reconstruction carrying citations, a proof argument, a timeline and a GEDCOM export — while provenance, explainability, auditability and **reproducibility** hold for every conclusion. Reproducibility is added to v3's list deliberately: identical inputs must yield identical confidence scores across runs, machines and model reloads.

---

## 2. Non-goals (v1)

Multi-user collaboration, work queues and review roles · paid or credentialed archive APIs · authenticated scraping of any site (including MyHeritage) · DNA/genetic genealogy · Kraken paleography model training · Kubernetes/CI-CD fleet infrastructure · Neo4j/Qdrant deployments (ports exist; adapters deferred) · mobile apps · real-time sync between machines.

---

## 3. Architecture decisions

| # | Decision | Replaces (v3) | Why |
|---|---|---|---|
| AD-1 | **Local-first single process.** FastAPI backend + Vite/React SPA served on `127.0.0.1:8765`. No Docker. | 7-container Compose stack ([v3:1107](docs/legacy/v3-SPEC.md)) | Docker is not installed on this machine; the mandated stack could never run. |
| AD-2 | **SQLite (WAL) + FTS5 + `sqlite-vec`** as system of record, behind a `GraphStore` port. Recursive CTEs for traversal. | Neo4j 5 + APOC + GDS | Zero-install; claims-as-nodes is naturally relational; personal-tree scale (10⁴–10⁵ persons) needs no graph DB. Neo4j remains an optional adapter. |
| AD-3 | **In-process job table** with `anyio` workers; LLM concurrency = 1 per loaded model slot. | Redis + worker fleet ([v3:1076](docs/legacy/v3-SPEC.md)) | LM Studio serves one model slot; a distributed queue adds failure modes without adding throughput. |
| AD-4 | **LM Studio is optional at runtime.** Preflight probes `GET /v1/models`; AI features disable themselves with clear guidance when unreachable. | Implicit always-available AI | Your local server is currently disabled (`enableLocalService = false`). All integrity guarantees are deterministic, so the app must not depend on a model. |
| AD-5 | **Deterministic adjudication.** Scoring/validation/contradictions/projection are pure functions. The LLM layer cannot write `Claim.status`, create a `Source`, or merge persons. | 14 cooperating agents doing evidence work ([v3:14782](docs/legacy/v3-SPEC.md)) | v3's scoring rules are arithmetic; routing them through a model destroys reproducibility, and an agent that both reads archives and writes claims is exactly the failure mode v3's forbidden-behaviours list exists to prevent. |
| AD-6 | **Local VLM transcription is primary** for handwriting and paleography (Qwen3.8-27B / gemma-4-12B with `mmproj`, already downloaded). Tesseract as fallback/grounding only. | Kraken + Tesseract primary, vision "future" ([v3:5553](docs/legacy/v3-SPEC.md)) | Training Kraken models for Spanish/Polish paleography is a research project; capable multilingual vision models are already on this machine. |
| AD-7 | **Embedding dimension is configuration, recorded in index metadata**, never hardcoded. Default target: `jina-embeddings-v4` (Matryoshka, ≤2048). Changing embedder triggers a re-index job. | `vector dimensions: 1536` ([v3:1185](docs/legacy/v3-SPEC.md)) | 1536 is OpenAI's `text-embedding-3-small`; you are not calling OpenAI. |
| AD-8 | **Token budget sized to the loaded model** (your configured default context is 8,192). Evidence packages are built against an explicit budget with priority-based truncation and a stated omission list. | Unlimited-length context priority lists ([v3:4908](docs/legacy/v3-SPEC.md)) | Otherwise retrieval silently overflows and answers degrade unpredictably. |
| AD-9 | **T0 capture carries v1.** Providers are tiered T0 (manual/file/GEDCOM), T1 (documented API + credentials, deferred), T2 (HTML retrieval, only after per-site ToS review). | 7 uniform connectors ([v3:2641](docs/legacy/v3-SPEC.md)) | Most target archives have no public programmatic search; the spec forbids bypassing auth. Manual capture is always available, ToS-clean, and usually the highest-quality evidence. |
| AD-10 | **MyHeritage integration = GEDCOM round-trip + user-captured citations.** No authenticated session scraping. | — (new) | MyHeritage exposes no general public records API for individual accounts; scripted access to a logged-in session breaches their ToS and risks your account. GEDCOM import/export is the sanctioned path, and it also exercises the round-trip-integrity requirement. |
| AD-11 | **Region packs** make geography declarative data. | Hardcoded country routing ([v3:2641-2700](docs/legacy/v3-SPEC.md)) | Requirement 3: adding Poland/Italy/France must not require code changes. |
| AD-12 | **Place authority = Wikidata QID** (+ optional GeoNames later), with historical jurisdiction chains. | `Place` with bare lat/lng, no authority ([v3:~1938](docs/legacy/v3-SPEC.md)) | FAN neighbour and migration inference both depend on two records meaning *the same place*; parish boundaries move over time. Wikidata's SPARQL endpoint needs no credentials. |
| AD-13 | **Living-person privacy is a first-class module.** Redaction applies to every export surface. | Absent from v3 (zero mentions of living persons/redaction) | EU-based research on real families; GDPR-relevant, and GEDCOM exports are commonly shared with relatives. |

---

## 4. Domain model

Carried forward from v3 §"Domain Model and Neo4j Evidence Graph" — this part of the original design is kept because it is correct.

**Fundamental principle:** evidence-first storage, never lineage-first. `Source → Evidence → Claim → Person`. Conclusions are derived; they are never primary objects.

Entities: `Person`, `Source`, `Evidence`, `Claim`, `Archive`/`Provider`, `Event`, `Place`, `Migration`, `NameVariant`, `Associate`, `Hypothesis`, `Contradiction`, `ResearchQuestion`, `ResearchTask`, `ResearchReport`, `MediaObject`, `TranscriptSegment`, `ProvenanceEvent`.

**Reified claims are mandatory.** The store SHALL NOT hold a direct child-of edge. A parent-child assertion is a `Claim` node with role edges to the child and each candidate parent; marriage likewise with two spouse roles. This is what allows competing hypotheses to coexist.

```
(:Claim {claim_type:'parent_child', status, confidence})
    -[:CHILD]->  (:Person)
    -[:PARENT]-> (:Person)     # one per candidate parent, across possibly several claims
```

Provenance chain (mandatory, enforced on write): `(Source)-[:CONTAINS]->(Evidence)-[:SUPPORTS]->(Claim)-[:ABOUT]->(Person)`; `(Source)-[:FROM_PROVIDER]->(Provider)`.

**Integrity rules — rejected at the repository layer, not in the UI:** orphan evidence; orphan claims; claims without evidence; evidence without source; `PROVEN` status without a complete provenance path. **Allowed by design:** conflicting evidence, multiple simultaneous hypotheses, duplicate candidates. **Never:** deleting provenance, overwriting a retrieved source record, fabricating a claim.

### Additions required in v4 (absent from v3)

- **Genealogical date type.** Structured value supporting exact, `ABT`, `BEF`, `AFT`, `INT`, `FROM`/`TO` ranges, interpreted (`Cal.`) and dual-dated values, plus a calendar marker for pre-1582 records. Comparison is a three-valued relation (`consistent` / `conflicting` / `indeterminate`) — never boolean equality. Uncertainty must survive end-to-end; inventing a missing day or month is forbidden.
- **Place authority.** `Place { qid, label, jurisdiction_chain[], from_year, to_year }`. Unresolved place strings stay as `PlaceCandidate` rows until resolved, and unresolved places must not participate in FAN/migration joins.
- **Derived tree projection.** The displayed tree is a pure function of claims: an edge exists if any claim for that pair has status `PROVEN` or `HIGHLY_LIKELY`; edge confidence = max over those claims; where two *different* parents are both `PROVEN` for the same child, mark `unresolved_conflict` and render **both** with a warning badge — never silently pick one.
- **Privacy fields.** `Person.living: bool | unknown`, derived (no death/burial event AND birth within 100 years OR any evidence of recent life), overridable by the user, driving redaction in AD-13.
- **Append-only provenance log.** Every mutation writes a `ProvenanceEvent { at, actor, action, entity, before_hash, after_hash, reason }`. Nothing is ever truly deleted; superseded records are tombstoned.

### Import identity and vendor data (from the observed MyHeritage profile)

Derived from a real export — full evidence in [docs/myheritage-export-profile.md](docs/myheritage-export-profile.md).

- **Idempotent re-import.** `external_ref(provider_id, tag, value) → entity_id` records producer-side identities (MyHeritage writes `_UID` on 48 of 49 records). Re-importing an updated export MUST update in place and report changes; it must never mint duplicate people. Match order: `external_ref` → strong identity candidate (≥90, still human-approved) → new person.
- **Married names are first-class.** MyHeritage writes `_MARNM` on 9 individuals. These map to an alternate surname plus a name-variant edge and stay searchable in both forms — Galician records routinely index a woman under her paternal *and* married surname.
- **Remote media.** `MediaObject` carries `url` as well as `path`; the URL is provenance and survives local caching. Fetching into the library is an explicit user action, never implicit.
- **Read QUAY when present** rather than inferring a tier; default by source type only when absent. Inline `SOUR <text>` without a pointer becomes a real `Source` record, never discarded.
- **Round-trip fidelity:** UTF-8 BOM stripped on read and reproducible on write, CRLF preserved, all 17 observed vendor tags carried verbatim. `FILE` handling is scoped to `OBJE` — `HEAD > FILE` holds the export banner, not media.

---

## 5. Normative confidence policy (fixes v3 blocker B)

v3 defined `PROVEN` four incompatible ways (90–100 / ≥95 / ≥85 → PROVEN / marriage min 90). v4 has **one** policy table, versioned in the database (`policy_version`), referenced by every module. No module may hardcode a threshold.

### Bands

| Band | Score |
|---|---|
| `proven` | 95–100 |
| `highly_likely` | 85–94 |
| `probable` | 70–84 |
| `possible` | 50–69 |
| `speculative` | 0–49 |

**Lifecycle vs gradation.** `ClaimStatus` ∈ {`HYPOTHESIS`, `PROVEN`, `REJECTED`} records where a claim sits in adjudication; the band above records how strongly it is supported. A claim may hold status `PROVEN` only when the gate below passes *and* its band is `proven`. No module may define its own status vocabulary or thresholds — both come from `domain/enums.py`, and this table is the only place the numbers are written down.

### Scoring function (closed form, deterministic)

For a claim with supporting evidence set *E*: `score = round(Σ wᵢ · sᵢ)` over the five components below, each `sᵢ ∈ [0,1]`. Weights are pack-overridable but default to v3's: **30 / 25 / 20 / 15 / 10**.

| Component | w | Definition |
|---|---|---|
| `source_quality` | 30 | `max(tier_score(e))` over *E* — the best document governs. Tier scores: T1 primary=1.00, T2 secondary=0.80, T3 contemporary narrative=0.60, T4 user-generated tree=0.25, T5 oral history=0.10. |
| `independence` | 25 | Let *K* = distinct record types in *E*, *R* = distinct providers. `clamp((K−1)·0.5 + (R−1)·0.3, 0, 1)`. Single source → 0; two types one provider → 0.5; two types two providers → 0.8; ≥3 types across providers → 1.0. |
| `corroboration` | 20 | Step function of |E|: 1→0.20, 2→0.60, 3→0.85, ≥4→1.00 (v3's example table, now normative). |
| `consistency` | 15 | No conflicting evidence → 1.0; conflict resolved in this claim's favour → 0.7; unresolved minor → 0.4; **unresolved major → 0.0**. |
| `event_proximity` | 10 | Mean over *E* of creation-date distance to the event: ≤1 yr→1.0, ≤5→0.85, ≤15→0.70, ≤40→0.60, >40 or unknown→0.40. |

Every component value is persisted alongside the score so a UI can show *how* 97 was reached (v3 §Required Explainability). Storage is one row per component in `claim_score_component`, carrying **the weight actually used**: weights are pack-overridable, so a stored `policy_version` alone would not pin them down, and an explanation must stay reproducible years later without knowing which region pack was active.

**Citation-level quality outranks tier.** GEDCOM 5.5.1 attaches `QUALITY_OF_DATA` (0–3) to the *citation* rather than the source — one register entry is primary information for the baptism it records and secondhand for a grandparent named in passing. So where the researcher asserted a quality on the `(Evidence)-[:SUPPORTS]->(Claim)` link, that assertion governs how the evidence counts toward `source_quality`; where none was made, the source's tier applies. `NULL` must remain distinguishable from an asserted `1` ("no quality stated"). RootsMagic and Gramps both carry this value on import and export, so a round-trip that dropped it would silently degrade someone else's research. The numeric mapping onto `source_quality` is fixed in Task 1.2 — the precedence rule is normative here, but thresholds belong to the policy module alone.

### Status gate — `PROVEN` requires **all** of

```
score >= 95
AND source_count            >= 2
AND independent_source_count>= 2
AND authority_backed_sources>= 1
AND provenance_complete      = true
AND unresolved_major_conflicts = 0
```

Any failure ⇒ status is at most `HIGHLY_LIKELY`, and the UI must state which condition failed. **This deliberately raises v3's Hypothesis-Promotion threshold from 85 to 95** (recorded in ADR-004) because 85 contradicted v3's own GPS acceptance criteria.

**Counting witnesses.** `source_count` is the number of distinct sources in *E*. `independent_source_count` counts **distinct root originals**: every source in *E* is walked up its `source_derivation` lineage to the record it was copied, indexed or transcribed from, and derivatives collapse onto that one record. This follows professional practice — an image and a transcription of the same register page are one witness, not two — rather than counting custodians, because MyHeritage and FamilySearch both hosting the same Santiago baptism would otherwise satisfy this gate with no corroboration at all, which is precisely the error it exists to prevent. A source with no recorded lineage counts as its own root: unknown provenance is not a hidden duplicate. The `independence` component above still uses providers and record types; that measures breadth of coverage on a graded scale, while this gate enforces a binary safety rule, so the two are deliberately computed differently. `authority_backed_sources` counts distinct sources whose tier can stand on its own as proof (T1–T3): it is the tree-source promotion rule above enforced at write time -- trees and oral histories may corroborate but can never by themselves satisfy `PROVEN`. Under default weights an all-tree claim cannot reach `proven` by score alone; the condition exists because weights are pack-overridable, and a rule only the score enforces stops being enforced the moment a pack re-weights.

### Other single-valued thresholds

| Rule | Value |
|---|---|
| Identity merge candidate | score ≥ 90 → `merge_candidate`; 70–89 → `manual_review`; < 70 → reject. **Never auto-merged, at any score.** |
| Merge signal weights | parents 40 · name 30 · birth year 20 · birth place 20 · spouse 20 · residence 15 (normalised to 100) |
| Tree-source promotion | A T4 user-generated tree record can never by itself satisfy `PROVEN`; it enters as `HYPOTHESIS` until a civil/parish/archive source corroborates. |
| Transcription review | ≥95 trusted · 80–94 review recommended · 70–79 manual review required · <70 uncertain (never auto-accepted) |

---

## 6. AI backend contract — local model servers

**Endpoint:** OpenAI-compatible, LM Studio default `http://localhost:1234/v1` (`GPRO_LMSTUDIO_BASE_URL`); Strata default `http://127.0.0.1:47831` (`GPRO_STRATA_BASE_URL`), selectable with `--backend` or `GPRO_AI_BACKEND`. v1 named LM Studio as the only provider and made a second one a question to ask; the user asked for Strata on 2026-11-10, which is recorded as [ADR-026](docs/adrs/ADR-026-a-second-backend-behind-one-registry.md). The client interface stays provider-neutral: no module outside `ai/backends.py` branches on a provider name.

| Capability | Endpoint | Notes |
|---|---|---|
| Preflight | `GET /v1/models` | Run at startup and on demand. Reports loaded model, context length, whether vision (`mmproj`) is available, whether embeddings work. Cached; surfaced in Settings. |
| Transcription (handwriting/paleography) | `POST /v1/chat/completions` with image content parts | Primary path for handwritten notes and parish records. Returns transcription + per-segment confidence. |
| Entity extraction | `POST /v1/chat/completions`, JSON-schema-constrained output, temperature 0 | Persons/places/dates/relationships/witnesses/occupation from transcript. |
| Narrative drafting | `POST /v1/chat/completions` | Proof-argument and report prose **from a deterministic evidence package only**. |
| Embeddings | `POST /v1/embeddings` | Dimension read back and recorded in index metadata (AD-7). |

**Hard rules.**

1. **The AI layer cannot write conclusions.** Its outputs land as `proposed_evidence` rows carrying model id, prompt hash, raw response and timestamp, awaiting human or deterministic-rule acceptance. Enforced by a repository-layer guard plus an automated test that attempts the forbidden writes and expects rejection.
2. **No fabricated citations.** Any generated text referencing a record must cite identifiers supplied in its input package; a validator rejects output containing person/place/date tokens absent from the package.
3. **Concurrency = 1** per loaded model slot, with a queue, long timeouts (transcription up to 300 s), and cancellation. Embedding batches never interleave with chat requests.
4. **Token budgeting.** Default budget derived from the loaded model's context minus response reserve; v3-style priority ordering is applied with explicit truncation and an `omitted_evidence` list returned to the UI. Your current default context is 8,192 tokens — retrieval must be designed for that, not for 128k.
5. **Determinism where possible.** Temperature 0 for extraction; prompt + model id recorded so any result can be reproduced or re-run after a model change.
6. **AI-optional.** Every AI feature has a manual equivalent reachable in ≤2 clicks from the same screen.

---

## 7. Region packs (extensibility requirement)

Adding a geography must not require code changes. A pack is declarative data under `packs/<locale>/<region>/`:

```yaml
# packs/es-ES/galicia/pack.yaml
id: es-ES.galicia
languages: [gl, es, la]
record_types:
  - { id: parish_baptism, tier: 1, expected_fields: [child_name, birth_date, baptism_date,
      father, mother, paternal_grandparents, maternal_grandparents, place, witnesses, notes],
      authority: "Diocesan / parroquia" }
  - { id: civil_birth,    tier: 1, from_year: 1871, authority: "Registro Civil" }   # Spain's civil registration cutover
  - { id: parish_marriage,tier: 1, expected_fields: [spouses, parents, witnesses, dispensation, place] }
  - { id: parish_burial,  tier: 1, expected_fields: [deceased, death_date, burial_date,
      sacraments, testament, place] }
naming:
  surname_order: [paternal, maternal]     # Galician/Spanish two-surname convention
  patronymics: true
  castilianisation_risk: true             # Argentine records recast Gl/Es names
name_variant_rules: [x_j_g_swap, u_o_confusion, ll_y_swap, b_v_swap, iberian_phonetics]
paleography_hints: [latin_interrogations, abbreviations_fr_de_que, dual_dating_pre_1582]
place_authority: { primary: wikidata, jurisdiction_chain_required: true }
corridors: [es-ES.galicia -> ar.buenos_aires, es-ES.galicia -> ar.montevideo]
providers_free: [openarchieven] # one ToS-reviewed free adapter; other providers require their own review
```

**Name variant rules are ids resolved against `normalization/names.py`'s registry** (Task 0.4), which ships `x_j_g_swap`, `u_o_confusion`, `ll_y_swap`, `b_v_swap` and the opt-in `iberian_phonetics`. An id with no implementation fails pack validation rather than being skipped — a silently missing rule would quietly move confidence numbers. Three properties of this registry are deliberate:

- **Case and accent folding is universal, not a pack rule.** It lives in `normalization/text.py`, so it is not listed here; only *region-specific* letter trades are.
- **Sound-based folding is opt-in.** Mapping `z` onto `s` is right for Galicia and wrong for Poland, so the engine assumes nothing until a pack names `iberian_phonetics`. This is what keeps "add Polish with no code changes" true rather than scoring Polish names through Iberian rules.
- **Application order belongs to the engine.** Each rule declares a phase (letter trades before sound folding); packs declare only *which* rules apply, so reordering a `pack.yaml` list cannot change a score.

Hypocorisms (`Pepe` = `José`) are language data, not orthography: a pack supplies them as equivalence groups and the engine ships none.

`packs/ar/` carries the receiving side (immigration/naturalisation/cementery record types, Italian and Polish name recast rules). `pl`, `it`, `fr` packs are added later with **no engine changes**; the engine reads only pack fields. Where a fact is genuinely universal it lives in code; anything region-dependent lives in a pack.

**Free-source candidates for M3** were checked before implementation. Open Archives is the first enabled adapter: its public JSON search/show endpoints require no credentials, its 4 requests/second ceiling is enforced, and its ToS/API findings plus recorded contract fixtures are in [docs/open-archives-provider.md](docs/open-archives-provider.md). Other candidates (PARES/AGI, diocesan and provincial viewers, Argentina's migration index, place authorities and open cemetery indexes) remain unregistered until their own ToS/API checks. FamilySearch-style credentialed sources remain excluded by decision 4.

---

## 8. Commands

Python is managed by `uv` and pinned to **3.12** (`>=3.12,<3.13`) — the machine's default `python` is 3.14, where several required packages lack mature wheels; uv already has CPython 3.12.11 installed locally.

```bash
# Setup
uv sync                                    # install backend + dev deps from uv.lock
cd web && npm install                      # frontend deps (Node 26)

# Develop
uv run gpro serve                          # http://127.0.0.1:8765  (API + built SPA)
uv run gpro serve --reload                 # API autoreload
cd web && npm run dev                      # Vite dev server, proxies /api to :8765

# Quality gates (all must pass before commit)
uv run pytest -q --cov=src --cov-report=term-missing
uv run ruff check src tests                # lint
uv run ruff format --check src tests       # format
uv run mypy src                            # strict on domain/normalization/evidence/gedcom
cd web && npm run lint && npm run test -- --run && npm run build

# Data operations
uv run gpro db init                        # create + migrate data/genealogy.db
uv run gpro db backup  --out backups/      # lossless JSONL snapshot
uv run gpro db restore --in  backups/<file>.jsonl.gz
uv run gpro ai preflight                   # probe the model server, report models/capabilities
uv run gpro ai transcribe page.jpg         # VLM transcription -> proposals in the review queue
uv run gpro ai draft <claim-id>            # proof argument drafted from the chain, then guarded
uv run gpro gedcom inspect <file>          # parse report: records, unknown tags, repair plan
uv run gpro gedcom import  <file> --dry-run
uv run gpro gedcom export  <file>          # write the database out as 5.5.1 (--dry-run to preview)
uv run gpro pack list                      # packs on disk + the one this database is bound to
uv run gpro pack set es-ES.galicia --db fam.db   # bind a region pack (validated before binding)
uv run gpro pack clear --db fam.db         # back to shipped defaults
uv run gpro archive providers              # providers, terms check and access tier
uv run gpro archive search "Aurora Núñez" --provider openarchieven --limit 10
uv run gpro archive fetch openarchieven <archive:record-id>
uv run gpro merge suggest <person-a> <person-b> --provider openarchieven \
  --reference <archive:record-id> --signals '{"parents":1,"name":1,"birth_year":1,"birth_place":1,"spouse":1}' --note "source comparison"
uv run gpro merge queue                     # pending identity suggestions; no person is merged

# Read the research (all of these also exist as HTTP routes, SPEC §9)
uv run gpro tree <person-id>               # the family line, gaps drawn dashed
uv run gpro person <person-id>            # identity, events, evidence, gaps, next steps
uv run gpro chain <claim-id>              # a conclusion's whole reasoning path
uv run gpro conflicts                     # open disagreements, both sides
uv run gpro conflicts scan                # file the disagreements the corpus already contains
uv run gpro coverage                      # who is sourced, who is not, and the next step
uv run gpro review queue                  # machine proposals awaiting a human
```

---

## 9. Project structure

```
D:/Code/Genealogy-pro/
├── SPEC.md · CAPABILITY-MAP.md · README.md · CHANGELOG.md · LICENSE
├── pyproject.toml · uv.lock · .gitignore · .editorconfig
├── src/genealogy_pro/
│   ├── domain/            # entities, ids (uuid v7), value objects, invariants      [domain-model]
│   ├── normalization/     # dates.py names.py places.py                             [normalization]
│   ├── storage/           # engine.py migrations/ repositories.py provenance_log.py
│   │                      # backup.py graph_store_sqlite.py fts.py migrator.py codec.py
│   │                      # pack_binding.py            ← which region pack this db uses  [storage-sqlite]
│   ├── evidence/          # policy.py scoring.py rescoring.py validation.py contradictions.py
│   │                      # projection.py chain.py timeline.py tree_view.py coverage.py
│   │                      # conflict_scan.py   ← NO imports from ai/ or providers/       [evidence-engine]
│   ├── gedcom/            # tokenizer.py parse/ serialize/ repair/ mapping.py importer.py
│   │                      # report.py gaps.py escape.py                                [gedcom]
│   ├── capture/           # evidence.py media.py                                     [capture-manual]
│   ├── review/            # intake.py queue.py            ← the only AI write door      [transcription-extraction]
│   ├── packs/             # loader.py registry.py       (+ repo-root packs/)           [region-packs]
│   ├── ai/                # backends.py lmstudio.py strata.py transcription.py extraction.py
│   │                      # narrative.py guard.py   ← reads domain only, never evidence/  [model-bridge, transcription-extraction]
│   ├── providers/         # base.py registry.py cache.py ratelimit.py    (M3)         [archive-connectors]
│   ├── privacy/           # living.py redact.py        ← AD-13, one rule, one place    [privacy-export]
│   ├── reports/           # document.py argument.py    ← HTML + print CSS, no PDF lib  [reports]
│   ├── identity/ fan/ migration/ graphrag/ planner/                      (M3–M5)
│   ├── mcp_server/        # read-only tool definitions                       (M6)     [mcp-server]
│   └── app/               # cli.py main.py routes/{ai,chain,conflicts,coverage,review,tree,report,export}
│                          # deps.py errors.py exit_codes.py
│                          # schemas.py + one *_view.py / *_commands.py per surface     [app-shell-ui backend]
│                          # ai_commands.py transcribe_commands.py draft_commands.py draft_package.py
│                          # privacy_view.py privacy_commands.py data_export.py erasure.py
│                          # report_view.py report_commands.py
├── packs/es-ES/galicia/ · packs/ar/            # declarative region data
├── web/                   # Vite + React + TS SPA: src/{components, views, lib}
├── data/                  # RUNTIME — gitignored: genealogy.db, media/, exports/, backups/
├── tests/
│   ├── unit/  integration/  e2e/    # e2e is the Playwright path: capture → review → tree → report
│   └── fixtures/          # gedcom/ (incl. myheritage_sample/), llm/ (recorded replays), images/,
│                          # reports/ (golden HTML the renderer must match byte for byte)
└── docs/                  # DESIGN-REVIEW.md · adrs/ · packs.md · ui.md · privacy.md
```

Module ids from [CAPABILITY-MAP.md](CAPABILITY-MAP.md) map 1:1 to directories; a module's tests live at the mirrored path under `tests/`.

---

## 10. Code style

Python: `ruff` (lint + format, line length 100), `mypy --strict` on `domain/`, `normalization/`, `evidence/`, `gedcom/`; Pydantic v2 models at boundaries; frozen dataclasses or `@dataclass(frozen=True)` for pure values. Naming: `snake_case` modules matching module ids, `PascalCase` domain types, `StrEnum` for statuses/bands, no abbreviations except established genealogy terms (`gedcom`, `quay`, `fan`). Docstrings state the rule and cite the spec section — a scoring function should say *why* 0.85.

```python
# src/genealogy_pro/evidence/scoring.py
"""Confidence scoring. SPEC §5 — deterministic, no LLM, no I/O."""
from genealogy_pro.domain import EvidenceSet, ComponentScores, ConfidenceBand
from genealogy_pro.evidence.policy import Policy

def independence_score(evidence: EvidenceSet) -> float:
    """Distinct record types and distinct providers, per SPEC §5.

    Two documents of the same type from one repository are not independent;
    a birth certificate plus a marriage record is. Returns 0 for a lone source.
    """
    k = len({e.record_type for e in evidence})
    r = len({e.provider for e in evidence})
    return clamp((k - 1) * 0.5 + (r - 1) * 0.3, 0.0, 1.0)

def score_claim(evidence: EvidenceSet, conflicts: ConflictSet,
                event_date: GenealogicalDate, policy: Policy = Policy.current()) -> ComponentScores:
    """Pure function: identical inputs always yield an identical score."""
    components = {
        "source_quality":  max((tier_score(e.tier) for e in evidence), default=0.0),
        "independence":    independence_score(evidence),
        "corroboration":   corroboration_score(len(evidence)),
        "consistency":     consistency_score(conflicts, event_date),
        "event_proximity": mean(event_proximity(e.created_or_published, event_date) for e in evidence),
    }
    total = round(sum(policy.weights[k] * v for k, v in components.items()))
    return ComponentScores(
        policy_version=policy.version, components=components, total=total,
        band=ConfidenceBand.from_score(total),
        provenance_complete=evidence.has_full_provenance(),
        unresolved_major_conflicts=len(conflicts.major_unresolved()),
    )
```

TypeScript: `eslint` + `prettier`, strict `tsconfig`, functional components with hooks, TanStack Query for server state (no global store beyond UI chrome), no `any`. Design language is quiet and dense — this is a research tool; evidence panels are always visible next to conclusions, never hidden behind an icon.

---

## 11. Testing strategy

**Framework:** `pytest` (+ `hypothesis` for property tests) backend; `vitest` + React Testing Library frontend; Playwright for a small set of critical UI paths (M2+). **No live model and no network in CI** — AI calls replay from recorded fixtures (`tests/fixtures/llm/`), captured once against your actual models by `scripts/record_llm_fixtures.py <backend> <page-image>`, which records refusals as well as responses (see [ADR-027](docs/adrs/ADR-027-ai-tests-replay-recorded-bytes.md)). Re-run it when a model is swapped; the fixture diff is the evidence of what changed.

| Level | Covers |
|---|---|
| Unit | Date grammar, name variants, scoring components, policy gate, GEDCOM tokenizer, projection rules |
| Property (hypothesis) | Date parse/format round-trip; score monotonicity (adding independent corroborating evidence never lowers a score); **GEDCOM import→export is byte-stable for unknown tags**; projection determinism under claim-order permutation |
| Integration | Repository + provenance log invariants; migration up/down; backup/restore identity; FTS5/vector retrieval against seeded fixtures |
| Contract | Provider interface conformance per adapter (fixture-driven); the chat client against a stubbed OpenAI-compatible server, including timeouts, malformed JSON, a cut-off answer and a refusal with no vision encoder |
| Invariant suite | Seeded corpus asserting: no claim without evidence path; no `PROVEN` failing the §5 gate; no auto-merge ever recorded; every mutation has a `ProvenanceEvent`; explainability chain retrievable for 100% of conclusions |
| Golden-file | Reports and proof arguments rendered from fixed data produce stable HTML (diff = review signal) |

**Risk-weighted coverage gates** (replacing v3's blanket 90%, which spent effort on plumbing while leaving risky code unspecified):

```
domain/*, normalization/*                                   ≥ 95% branch
evidence/policy.py, evidence/scoring.py                     ≥ 95% branch
gedcom/ (parse, serialize, repair)                          ≥ 95% branch
privacy/, reports/                                          ≥ 95% branch
storage/, capture/, packs/                                  ≥ 85% branch
app/routes                                                  ≥ 75% branch
providers/, ai/                                             ≥ 60% branch + mandatory contract tests
web/src/views                                               component tests on evidence/provenance paths
```

**Measured how**, because "branch" has already meant two different things in this project: the metric is coverage.py's `percent_branches_covered` (`coverage json` → `summary.percent_branches_covered_display`), never the blended `percent_covered`, which mixes statements with branches and always reads higher. Ratified at the M0 checkpoint (2026-10-25) along with adding `domain/*` to the top tier — under the strict metric three modules sat below a floor they had been reported as meeting, and every uncovered line was a guard no test had ever driven. Re-measure at each milestone checkpoint rather than trusting an earlier snapshot.

Every bug fix starts with a failing test reproducing it. A test is never deleted, skipped or weakened to make CI green — that requires your explicit approval (see Boundaries).

---

## 12. Boundaries

**Always do**
- Run the full quality gate (§8) before any commit; write the failing test first for every bug fix.
- Persist provenance on every write: source, citation, provider, retrieval timestamp, confidence, model id when AI-assisted.
- Keep `evidence/` free of imports from `ai/`, `providers/`, `app/`, `capture/` and `review/`, and keep `ai/` free of imports from the layers that write. Enforced in CI by `tests/unit/test_layering.py`, which reads the import graph with the standard library's `ast` module rather than trusting a comment (ADR-029).
- Preserve unknown GEDCOM tags verbatim (round-trip integrity is a correctness property, not a nicety).
- Tombstone rather than delete; append to the provenance log.
- Take a `gpro db backup` before every migration and test restore on one fixture DB.
- Update this spec in the same change when behaviour or thresholds move; record threshold changes as ADRs.

**Ask first**
- Any storage schema/migration change, or changing a confidence-policy value (§5) — these alter research conclusions retroactively.
- Adding a dependency, adding an archive provider, or any network access beyond LM Studio in v1.
- Anything touching authenticated pages of third-party sites (MyHeritage included), even read-only with your credentials.
- Weakening/skipping tests, lowering coverage thresholds, adding lint suppressions.
- Changing the review-queue rule that lets AI output become evidence.

**Never do**
- Fabricate or infer a source, citation, person or record; invent missing date/day/month text.
- Set `Claim.status` from LLM output, auto-merge people at any score, or delete provenance/contradictions.
- Commit secrets, credentials, `data/`, media files, or exported GEDCOMs containing living persons.
- Push to a remote without your explicit request.
- Edit the archived v3 reference under `docs/legacy/`, or the external scaffold it was copied from — both are read-only.

---

## 13. Performance targets (local-realistic)

| Operation | Target |
|---|---|
| Deterministic read (person, timeline, tree ≤500 nodes, provenance chain) | p95 < 200 ms |
| Evidence scoring for one claim | < 10 ms |
| GEDCOM import of a 10 MB / ~30k-record file | < 60 s with progress + repair report |
| Graph traversal (ancestors to depth 8) | p95 < 400 ms |
| VLM transcription, one 300 dpi page | p95 < 60 s on your hardware; hard cap 300 s, cancellable |
| Hybrid retrieval + cited answer (8k context) | p95 < 25 s |

v3's targets assumed server-side infrastructure and cloud models; these reflect a single local model slot. Exceeding a target is a defect to investigate, not a threshold to quietly edit.

The VLM row is checked against recorded bytes, not a claim: `scripts/record_llm_fixtures.py` stores each page's pass count and the sum of its round-trip seconds in `tests/fixtures/llm/`, and `tests/integration/test_ai_recorded_fixtures.py` asserts that number against the target — the same way the import and graph rows are pinned by tests (SPEC §11, [ADR-027](docs/adrs/ADR-027-ai-tests-replay-recorded-bytes.md)). A recorded page that took 57.4 s in two passes is evidence the target is reachable on this machine; a corridor that later takes 90 s fails the test rather than quietly redefining the target.

---

## 14. Milestone acceptance criteria

**M0 — foundation.** `gpro db init` creates a migrated DB; date grammar parses/round-trips all v3-style and GEDCOM-style values under property tests; name variant rules pass the Galician/Spanish fixture set; provenance log records every mutation; backup→restore is byte-identical on a seeded corpus.

**M1 — first usable app.**
1. MyHeritage GEDCOM imports with a repair report; all 17 observed vendor tags preserved and re-exported verbatim; round-trip property test passes (import → export → import yields an identical model); re-importing the same file is a no-op, and importing an updated file updates via `_UID` instead of duplicating.
   1a. **Coverage-first framing.** The observed tree has 4 sourced individuals out of 35 and zero notes, so almost everything arrives as `HYPOTHESIS` with no evidence — correct, but it must present as a ranked research-gap report (who lacks sources, who lacks dates/places, cheapest next step per gap). The dashboard headline is source coverage, not person count.
2. Photo/scan of a handwritten note → VLM transcription with per-segment confidence → proposed persons/places/dates/relationships → review queue where each item is accepted, edited or rejected.
3. Evidence-scored tree renders; every edge shows band + evidence count; competing parentage renders as `unresolved_conflict` showing both candidates.
4. Clicking any conclusion returns the full chain of §1 story 5, and states which gate condition failed when not proven.
5. Contradictions surface in a dedicated view with supporting sources per side.
6. GEDCOM export re-importable by the same tool without loss; warnings list anything GEDCOM cannot carry (claims/hypotheses/QUAY provenance).
7. **The model server off ⇒ all of 1, 3, 4, 5, 6 still work**, with AI affordances visibly disabled rather than erroring.

**M2.** Research report + proof argument generated from evidence packages, printable to HTML/PDF; living-person redaction verified on every export surface; GDPR data export works; Playwright covers capture→review→tree→report.

**M3.** ≥1 free provider adapter passing contract tests with recorded fixtures and a documented ToS check; identity merge-candidate queue with review UI; still zero auto-merges (asserted by test).

**M4.** Cited answers within token budget, with `omitted_evidence` disclosure; refuse-to-answer gate returns "insufficient evidence" rather than guessing; planner produces deterministic task lists and gap reports.

**M5–M6.** FAN clusters + repetition scoring on Galician witnesses/godparents; Galicia→Argentina corridor reconstruction with chain-migration clusters; read-only MCP server exposing the four tools, usable from LM Studio chat against a real database.

---

## 15. Open questions

1. ~~MyHeritage sample file~~ **Resolved 2026-10-23.** A real export was analysed; findings and the resulting requirements are in [docs/myheritage-export-profile.md](docs/myheritage-export-profile.md). Answers: media arrives as **remote https URLs**, not files (30 of them); 35 persons / 13 families / 1 source record / **0 notes**; 17 vendor tags including `_UID` and `_MARNM`. Still unverified: how MyHeritage encodes **approximate** dates — the sample contains only exact `D MON YYYY`, so Task 0.3 builds its own approximate-date corpus.
2. **Media handling.** If MyHeritage's GEDCOM lacks images, is the plan to keep originals on disk (app-managed library under `data/media/`), or scan/photograph everything yourself?
3. **Handwritten notes — what kind?** Your own research notes, family letters/oral history (Tier 5 oral-history evidence), or archival documents (Tier 1–2)? This changes default tiers and prompts; all three are supported, but the defaults differ.
4. **Pack scope for "whole Spain".** Ship `es-ES/galicia` + a generic `es-ES` fallback in M1, or wait for province-level packs? Default: both, with Galicia overriding.
5. **App packaging later.** Browser-on-localhost is fine for v1; do you eventually want a packaged desktop binary (Tauri/PyInstaller) and a Windows start-menu entry? Affects whether I keep the launcher CLI clean from M0. Default: yes, but deferred to post-v1.
6. **Audio notes?** LM Studio exposes local transcription (`/v1/audio/transcriptions`); if you have recorded family interviews, an audio capture path is cheap to add in M2.
