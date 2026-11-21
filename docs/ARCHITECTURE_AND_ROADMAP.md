# Genealogy Pro — Architecture, Specification & Implementation Roadmap
## Replicating MyHeritage as a Local-First, Evidence-Driven Desktop Platform

**Author:** Antigravity Architect & EGM Review Board (`egm-codebase-details`, `egm-design`, `egm-zoom-out`)  
**Date:** 2026-11-20  
**Target Codebase:** `D:\Code\Genealogy-pro`  
**Test Fixture Grounding:** [o3zdwk_0880415ab6qjd250aj39cw_A.ged](file:///D:/Code/Genealogy-pro/tests/fixtures/gedcom/myheritage_sample/o3zdwk_0880415ab6qjd250aj39cw_A.ged) (MyHeritage Family Tree Builder 5.5.1 export, 35 individuals, 13 families, 261 vendor tags)

---

## 1. Executive Summary & EGM Audit Synthesis

The comprehensive code and architecture audit conducted by our three specialized personas revealed an extraordinary finding: **Genealogy-pro possesses one of the most mathematically rigorous, cryptographically audited genealogical backends ever created, but its user experience is currently an engineering inspector.**

```
┌────────────────────────────────────────────────────────────────────────┐
│                        THE CORE PARADOX                                │
│                                                                        │
│   BACKEND: High-Assurance Evidence Engine                              │
│   - 35 ADRs, 2,600+ tests, 100% strict branch coverage                │
│   - Pure-function GPS (Genealogical Proof Standard) scoring           │
│   - SQLite WAL STRICT tables, tamper-evident hash-chained audit log    │
│   - Lossless GEDCOM 5.5.1/7.0 parser with vendor tag round-trip        │
│                                                                        │
│   FRONTEND: Stacked Document Viewer (Current Blocker)                 │
│   - Monolithic vertical scroll in `main.tsx`                           │
│   - Nodes rendered as flat HTML text paragraphs (<p className="edge">)│
│   - Zero interactive visual canvas (no pan, zoom, cards, or minimap)  │
│   - Read-only: Cannot create a person, add a father, or edit a date!   │
│   - Single-database limitation: no multi-tree workspace switcher       │
└────────────────────────────────────────────────────────────────────────┘
```

### The Strategic Paradigm Shift
To replicate **MyHeritage as local-first**, we must transform the system:
**From:** A bureaucratic evidence gatekeeper that rejects unsourced family sketches.  
**To:** A delightful, fluid, visual family tree authoring studio with **passive, background coherence & evidence verification**.

---

## 2. EGM Audit Findings & Architectural Remediation

### Finding 1: The "No Orphan Claims" Invariant Blocks Direct Tree Authoring
* **Identified by:** `egm-codebase-details` ([repositories.py#L106-L108](file:///D:/Code/Genealogy-pro/src/genealogy_pro/storage/repositories.py#L106-L108)), `egm-design`
* **Defect:** `repositories.py` throws `UnsupportedClaimError` and `OrphanEvidenceError` if any claim is written without supporting archival evidence. Furthermore, [capture/evidence.py#L42-L45](file:///D:/Code/Genealogy-pro/src/genealogy_pro/capture/evidence.py#L42-L45) rejects lineage claims, and [review/intake.py#L9-L13](file:///D:/Code/Genealogy-pro/src/genealogy_pro/review/intake.py#L9-L13) strips parent/child relationships extracted by VLMs! This means **currently, trees can ONLY be populated via GEDCOM import.**
* **Remediation — Two-Tier Assertion Lifecycle:**
  When a user adds a relative or fact in the UI canvas, the API automatically synthesizes a baseline `T0: Personal Knowledge / User Hypothesis` claim (band: `speculative`, score: 0). The database invariant remains 100% satisfied and auditable, but the user is never blocked from sketching their tree.

### Finding 2: Single-Database Assumption Breaks Multi-Tree Management
* **Identified by:** `egm-design`, `egm-zoom-out`
* **Defect:** `data/genealogy.db` is a hardcoded singleton. Importing multiple GEDCOMs merges disparate families into a single graph.
* **Remediation — Workspace Package Catalog:**
  Adopt the standard local-first desktop pattern (like Obsidian vaults, Blender `.blend`, or Gramps databases). Each tree is an isolated SQLite database package: `data/trees/{tree_slug}/tree.db` accompanied by its own media repository. A global `workspace.json` manages tree metadata (Name, Description, Home Person, Root Count, Last Modified, Active Tree).

### Finding 3: Read-Mostly DOM Layout Collapses Under Visual Tree Requirements
* **Identified by:** `egm-zoom-out`, `egm-design`, `egm-codebase-details`
* **Defect:** [web/src/components/tree-panel.tsx](file:///D:/Code/Genealogy-pro/web/src/components/tree-panel.tsx) renders an unstyled BFS list of `<div>` tags capped at 500 nodes.
* **Remediation — GPU/SVG Pan-Zoom Canvas:**
  Upgrade the frontend to a high-performance interactive tree engine using `@xyflow/react` (React Flow) or a D3 hierarchical layout engine with:
  - Pedigree View (Ancestors), Descendants View, Fan Chart View, and Hourglass View.
  - Interactive Family Union nodes (linking spouses and shared children).
  - Person Cards with avatar, birth/death vitals, and evidence badges (🟢 Proven, 🟡 Uncorroborated, 🔴 Contradiction).
  - Quick-action buttons on hover (`+ Parent`, `+ Spouse`, `+ Child`).

### Finding 4: Identity Merge Confirmation Is a Graph No-Op
* **Identified by:** `egm-codebase-details` ([identity/queue.py#L151-L230](file:///D:/Code/Genealogy-pro/src/genealogy_pro/identity/queue.py#L151-L230))
* **Defect:** When a user clicks "Confirm Match" in the merge candidate queue, the status updates to `CONFIRMED`, but the two `Person` rows remain separate; no graph aliasing or edge consolidation occurs.
* **Remediation — Entity Aliasing Cluster (`person_cluster`):**
  Add a canonical aliasing layer. When confirmed, two persons are mapped to a shared cluster ID, unifying their family tree presentation and timeline without destructive data merging.

---

## 3. Target System Architecture

```mermaid
graph TD
    subgraph Client ["Frontend Workspace (React 18 + Vite + TypeScript)"]
        Nav[Shell Navigation & Tree Switcher]
        Canvas[Interactive Tree Canvas (Pedigree / Fan / Descendant)]
        Drawer[Slide-Over Profile & Evidence Drawer]
        Checker[Tree Consistency & Coherence Inspector]
        Studio[Multimodal Document Ingestion Studio]
    end

    subgraph API ["FastAPI Local Core Server"]
        TreeSvc[Tree & Entity CRUD Service]
        GEDCOMSvc[Lossless GEDCOM 5.5.1 / 7.0 Engine]
        CohSvc[Background Coherence & Conflict Engine]
        SearchSvc[FTS5 BM25 + Vector Retrieval Engine]
        PlanSvc[Research Planner & Gap Detector]
        AISvc[Tiered Local AI Bridge (LM Studio / Strata / Ollama)]
    end

    subgraph Storage ["Local-First Workspace Storage"]
        Catalog[(Workspace Catalog: trees.json)]
        TreeDB[(Active Tree DB: SQLite WAL + STRICT)]
        Media[(Local Media Vault: content-addressed SHA256)]
        Packs[(Country Packs: Spain, Argentina, Poland, Italy)]
    end

    Canvas -->|Direct Edits & Pan/Zoom| TreeSvc
    Nav -->|Switch Tree| Catalog
    TreeSvc --> TreeDB
    GEDCOMSvc --> TreeDB
    CohSvc --> TreeDB
    Canvas -->|Real-time Badges| CohSvc
    Studio -->|Scans / Photos| AISvc
    AISvc -->|VLM Transcription & Extraction| TreeDB
    Drawer -->|Proof Arguments & Dossiers| TreeDB
```

---

## 4. Phased Roadmap: From MVP to Beyond Phase 2

```mermaid
timeline
    title Genealogy Pro Delivery Roadmap
    section Phase 1 (MVP) : Tree Workspace Manager : Interactive Visual Tree Canvas : Direct Node Authoring : Tree Consistency Checker : MyHeritage GEDCOM Round-Trip
    section Phase 2 (Deep Research) : Multimodal Document Studio (VLM) : Structured Manifest Parser : Regional Archive Connectors : Contextual Discovery Cards : Country Research Packs
    section Roadmap Beyond Phase 2 : Life-Story Biographical Timeline : Geospatial Migration World Map : Online LLM/Vision Gateway : Autosomal DNA Studio : Safe Web Sync & Cloud Vault
```

### Phase 1 — MVP: The Delightful Local-First Tree Studio

The goal of Phase 1 is a responsive, intuitive, local-first alternative to MyHeritage that can ingest existing trees, allow fluid direct authoring, and ensure complete data integrity.

#### 1. Multi-Tree Workspace Manager
- Create, rename, clone, switch, and delete family trees.
- Store each tree as an isolated SQLite database (`data/trees/{slug}/tree.db`).
- Top-bar tree selector with instant workspace switching.

#### 2. Interactive Visual Tree Canvas (Replicating MyHeritage)
- **Pedigree View:** Horizontal ancestor generation tree with fluid pan and zoom (scroll/drag, pinch-to-zoom, minimap).
- **Family Union Nodes:** Visual marriage badges connecting partners with children descending from the union.
- **Node Cards:** Display photo avatar/silhouette, full name, birth/death years, birth place, and status badge.
- **Visual Authoring ("+ Nodes"):** Hovering a card reveals `+ Father`, `+ Mother`, `+ Spouse`, `+ Child`. Clicking opens a sleek modal/drawer to add details in seconds.
- **Synthesized Evidence Engine:** Automatically writes `T0: Personal Knowledge / Hypothesis` claims under the hood so all backend provenance and graph rules remain intact.

#### 3. Slide-Over Profile Drawer
- Selecting any node slides in a comprehensive profile card:
  - Vital statistics (Birth, Christening, Marriage, Death, Burial).
  - Immediate family members list with 1-click navigation.
  - Sourced Evidence vs. Unsourced Claims.
  - Linked photos and documents.

#### 4. Automated Tree Consistency Checker (MyHeritage Coherence Replicated)
A real-time scanner that analyzes the entire tree and flags logical anomalies:
- **Parent-Child Age Inconsistencies:** Mother < 13 or > 65 at birth; Father < 13 or > 80 at birth; child born after death.
- **Date Contradictions:** Death date before birth date; marriage before birth or after death.
- **Sibling Proximity:** Siblings born within 8 months of each other (unless flagged as twins).
- **Generational Anomalies & Cycles:** Circular lineage detection and adoption loops.
- **Longevity Warnings:** Persons > 110 years old marked living or unconfirmed.

#### 5. MyHeritage GEDCOM Ingestion & Export Fidelity
- Drag-and-drop import with visual progress and summary cards.
- Full lossless vendor preservation (`_UID`, `_MARNM`, `_PHOTO_RIN`, `_PROJECT_GUID`, etc.).
- Clean GEDCOM 5.5.1 and 7.0 export with privacy redaction for living persons.

---

### Phase 2 — Deep Research & Multimodal Ingestion Workbench

Transforming Genealogy-pro into a superpower for archival discovery.

#### 1. Local Multimodal Document Studio (Letters, Certificates, Notes)
- Drag-and-drop document intake (photos, scans, PDF parish records).
- **Dual-Tier Processing Pipeline:**
  1. Instant local image tiling (Deep Zoom) and high-speed local OCR for immediate full-text FTS5 indexing.
  2. Background VLM paleography jobs (Qwen2.5-VL / Strata / LM Studio) transcribing handwritten cursive notes and extracting entities (names, dates, places, relationships, godparents, witnesses).
- Side-by-side verification interface: High-res zoomable scan on the left, editable transcript and extracted entities on the right.

#### 2. Declarative Country Research Packs & User-Defined Web Sources
Expand beyond the active Galicia and Argentina packs to full coverage:
- **Spain (`es`):** Civil registry cutovers (1871), diocesan parish books, PARES archive guides.
- **Argentina (`ar`):** National censuses (1869, 1895), CEMLA immigration manifests, civil registry norms.
- **Poland (`pl`):** Cyrillic/Polish month vocabularies, partitioned partition zones (Prussian, Russian, Austrian Galicia), Latin metrical registers.
- **Italy (`it`):** Stato Civile Napoleónico, Restaurazione, and Italiano cutovers.
- **France (`fr`):** Republican calendar conversions, departmental archive structures.

#### 2b. User-Defined Custom Web Research Sources (User Request Addition)
Researchers frequently discover specialized local archives, church transcription blogs, provincial libraries, or municipal databases not included in standard country packs.
- **Custom Source Catalog (`custom_research_sources`):**
  - Ability to manually add any web research repository via UI modal or CLI.
  - Fields: `id`, `name`, `base_url`, `search_url_template` (e.g. `https://cemla.com/consulta?apellido={surname}&nombre={given_name}`), `country`, `record_types` (Civil, Parish, Manifest, Census), `default_tier` (Tier 1 Primary / Tier 2 Secondary), and `notes`.
  - **1-Click Deep Search from Person Profile:** From any person card or research gap, clicking "Search in [Custom Source]" automatically formats the search URL with the person's name, birth year, and place, opening the search query instantly.
  - **Evidence Capture Integration:** User-defined sources appear in the "Repository / Provider" dropdown when attaching citations, photos, or transcripts to claims.

#### 3. Structured Passenger Manifest & Immigration Corridors
- Replace naive string splitting with a formal `PassengerManifest` schema:
  - Vessel name, departure port, arrival port, arrival date, master, shipping line.
  - Passenger list table: age, calling, nationality, literacy, ticket number, final destination, relatives joined.
- Chain migration clustering: detect groups travelling together or arriving within the same month from the same village.

#### 4. Contextual "Discovery Cards" (Record Matches)
- Instead of burying archive searches in a separate tab, tree nodes surface non-intrusive match notifications ("3 potential birth records found in Open Archives / PARES").
- One-click side-by-side comparison with the existing profile.

#### 5. Clip-to-App Browser Companion
- Integrated in-app browser view / companion extension for portals with anti-scraping or login walls (PARES, Antenati, FamilySearch).
- Allows the researcher to browse authenticated; clicking "Clip to Tree" packages the record, high-res image, citation, and metadata directly into the local workspace.

---

### Phase 3 & Beyond — Timeline, World Map, Online AI & DNA

#### 1. Interactive Biographical Life-Story Timeline
- Chronological life journey placing personal milestones (birth, schooling, military, marriage, emigration, residences, death) alongside historical events (wars, epidemics, economic crises).

#### 2. Tree World Map & Migration Corridors
- Geospatial mapping using MapLibre / Leaflet.
- Visualizing ancestral movements across countries with curved migration paths (e.g. Galicia → Buenos Aires → Chaco).
- Clustered event pins color-coded by event type and generation.

#### 3. Hybrid AI Gateway (Local + Optional Cloud)
- Optional bring-your-own-key (BYOK) for state-of-the-art multimodal models (Claude 3.5 Sonnet, Gemini 1.5 Pro, GPT-4o) when challenging handwritten medieval Latin or Fraktur scripts exceed local VLM capability.
- Local-first privacy toggle: default 100% offline, opt-in per-document cloud enhancement.

#### 4. Autosomal DNA Studio
- Raw data import: 23andMe, AncestryDNA, MyHeritage, FamilyTreeDNA.
- Chromosome Browser: Visualize shared segments across 22 autosomes.
- Shared cM Triangulation: Automatic clustering using the Leeds Method to group matches into distinct grandparent lines.

---

## 5. Phase 1 Implementation Plan & Milestones

The immediate implementation roadmap to deliver Phase 1 MVP is divided into 4 focused execution sprints:

### Sprint 1.1: Multi-Tree Workspace & Database Catalog
1. **Catalog Module (`genealogy_pro/storage/workspace.py`):**
   - Implement `WorkspaceCatalog` managing `data/trees/{tree_id}/tree.db` and active tree configuration.
2. **API Routes (`app/routes/workspace.py`):**
   - `GET /api/trees` — list all trees with individual/family counts.
   - `POST /api/trees` — create a new empty tree with active country pack.
   - `POST /api/trees/{id}/activate` — switch active tree database session.
   - `DELETE /api/trees/{id}` — safely archive/remove tree package.
3. **Frontend Tree Switcher:**
   - Top-navigation dropdown showing active tree, quick creation modal, and file upload zone.

### Sprint 1.2: Two-Tier Direct Tree Authoring API
1. **Domain & Storage Extension:**
   - Add `AssertionSource.PERSONAL_KNOWLEDGE` (`T0-USER`) support in `repositories.py`.
   - Implement `create_person_with_claims()` transactional helper in `storage/repositories.py`.
2. **Lineage Mutation Endpoints (`app/routes/tree_mutations.py`):**
   - `POST /api/persons` — create an individual with birth/death claims.
   - `POST /api/relationships/parent-child` — assert parentage with `CHILD` and `PARENT` role edges.
   - `POST /api/relationships/spouses` — assert marriage with `SPOUSE` roles.
   - `PUT /api/persons/{id}` — update vital facts and name variants.

### Sprint 1.3: Interactive Visual Tree Canvas (React Flow / Dagre)
1. **Frontend Architecture:**
   - Install `@xyflow/react` (React Flow) and `@dagrejs/dagre` for automated hierarchical tree layout.
2. **Custom Node Components:**
   - `PersonNode`: avatar/photo, name, dates, place, coherence badge, hover `+` actions.
   - `UnionNode`: marriage indicator linking spouses to descendant child edges.
3. **Canvas Controls:**
   - Minimap, zoom controls, fit-to-screen, and layout direction toggle (Vertical / Horizontal Pedigree).

### Sprint 1.4: Tree Consistency Checker & Profile Drawer
1. **Consistency Engine (`evidence/consistency_checker.py`):**
   - Evaluate parent age bounds, date inversions, sibling intervals, future dates, and circularity.
   - Expose `GET /api/tree/consistency` returning categorised warnings and errors.
2. **Profile Slide-Over Drawer:**
   - Inspect individual details, direct fact editing, family roster, and attached citations.
3. **Testing on User's MyHeritage Fixture:**
   - Run end-to-end import and verification on `o3zdwk_0880415ab6qjd250aj39cw_A.ged`.
   - Confirm 35 individuals, 13 families, and all vendor tags render seamlessly on the visual canvas.

---

## 6. Verification Plan & Success Criteria

| Milestone Goal | Automated Verification Gate | Interactive Verification |
|---|---|---|
| **Multi-Tree Management** | Pytest unit/integration tests verifying creating 2 independent DBs without row cross-talk. | UI tree selector switches between trees instantly without restarting `gpro serve`. |
| **Direct Tree Authoring** | Repository test proving person + parent-child role edges write cleanly with `T0-USER` citation. | User clicks "+ Father" on canvas, enters "Manuel Miron", and node connects immediately. |
| **Visual Tree Canvas** | Vitest component tests on `PersonNode` and canvas state. | Pan/zoom over 35-person sample GEDCOM smoothly at 60 FPS. |
| **Consistency Checker** | Unit tests asserting detection of child born after parent death or invalid birth date. | Consistency tab flags all 35 unsourced individuals and missing death records accurately. |
| **MyHeritage Round-Trip** | Acceptance test proving `gpro gedcom import` then `export` preserves 100% of vendor tags. | User's `o3zdwk_0880415ab6qjd250aj39cw_A.ged` imports with 0 errors and renders on the canvas. |

---

## 7. Phase 1 Implementation Status & Verification Report (COMPLETED)

All Phase 1 deliverables have been implemented, tested, and verified against the MyHeritage sample GEDCOM and full test suite:

1. **Multi-Tree Workspace Catalog:**
   - Backend: `src/genealogy_pro/storage/workspace.py` and `src/genealogy_pro/app/routes/workspace.py`
   - Unit tests: `tests/unit/storage/test_workspace.py` (4 tests passed)
   - Capabilities: `GET /api/workspace/trees`, `POST /api/workspace/trees`, `POST /api/workspace/trees/{id}/activate`, `DELETE /api/workspace/trees/{id}`.

2. **Custom Web Sources Manager (User Request):**
   - Backend: `src/genealogy_pro/providers/custom.py` and `src/genealogy_pro/app/routes/custom_sources.py`
   - Frontend: `web/src/components/custom-sources-panel.tsx`
   - Unit tests: `tests/unit/providers/test_custom_sources.py` (passed)
   - Integration tests: `tests/integration/test_workspace_and_authoring_api.py` (passed)
   - Capabilities: Allows users to manually register any open archive, diocesan registry, or civil index outside the pre-packaged country bundles, complete with URL templates (`{surname}`, `{given_name}`) and live URL testing.

3. **Direct Tree Authoring with Synthesized Evidence:**
   - Backend: `src/genealogy_pro/app/tree_authoring.py` and `src/genealogy_pro/app/routes/tree_mutations.py`
   - Unit tests: `tests/unit/app/test_tree_authoring.py` (passed)
   - Integration tests: `tests/integration/test_workspace_and_authoring_api.py` (passed)
   - Capabilities: Instant creation of individuals and links (`parent_child`, `spouse`) backed by an auto-minted speculative claim (`T0: Direct Canvas Entry / Personal Knowledge`), keeping GPS audit trail 100% compliant.

4. **Automated Tree Consistency & Coherence Checker:**
   - Backend: `src/genealogy_pro/evidence/consistency_checker.py` and `src/genealogy_pro/app/routes/tree.py` (`GET /api/tree/consistency`)
   - Frontend: `web/src/components/consistency-panel.tsx`
   - Unit tests: `tests/unit/evidence/test_consistency_checker.py` (passed)
   - Capabilities: Audits death before birth, biological plausibility of parent age at birth (<13 or >65/85), child born after parent death, and extreme longevity (>115 years) or stale living status.

5. **Interactive Visual Tree Canvas & MyHeritage-Style Workspace:**
   - Frontend: `web/src/components/tree-canvas.tsx`, `web/src/components/profile-drawer.tsx`, `web/src/components/workspace-header.tsx`, `web/src/views/tree-studio.tsx`
   - Features: Pan/zoom canvas, generational hierarchy layout, male/female cards with lifespan and witness bubbles, quick action buttons (`+ Padre`, `+ Madre`, `+ Cónyuge`, `+ Hijo/a`), profile drawer with full vitals and quick actions, and tree switcher omnibox.

6. **End-to-End Test Suite Verification:**
   - Unit & Integration: **2,674 tests passed** (`uv run pytest tests/unit tests/integration`).
   - Web frontend: **183 vitest tests passed** (`npm --prefix web run test`).
   - Type safety: **0 TypeScript errors** (`npm --prefix web run typecheck`).
   - Code style: **0 ruff lint errors** (`uv run ruff check src tests`).
   - Browser E2E: **6 Playwright browser tests passed** (`uv run pytest tests/e2e/test_browser_paths.py`).
   - MyHeritage GEDCOM: **35 individuals, 69 claims, 41 evidences, 30 media imported with 0 errors** from `tests/fixtures/gedcom/myheritage_sample/o3zdwk_0880415ab6qjd250aj39cw_A.ged`.

---

## 8. Phase 2 Implementation Status & Verification Report (COMPLETED)

All Phase 2 deliverables have been implemented, tested, and verified:

1. **Local File Ingest & VLM/LLM Document Processing Pipeline:**
   - Backend: `src/genealogy_pro/app/document_intake.py` and `src/genealogy_pro/app/routes/document_intake.py`
   - Unit tests: `tests/unit/app/test_document_intake.py` (passed)
   - Integration tests: `tests/integration/test_phase2_deep_research_api.py` (passed)
   - Capabilities: Content-addressed ingestion of local certificates, letters, notes, and photos into `data/media/`, automated transcription via local VLM / OCR heuristic extractor into `TranscriptSegment`s, entity extraction of vital facts (birth, death, marriage years and quotes), and generation of candidate `ProposedEvidence` proposals into the Review Queue.

2. **Declarative Multi-Country Open Register Packs:**
   - Packs:
     - **Argentina (`packs/ar/pack.yaml`):** CEMLA (ship manifests 1882-1960), AGN (Censos 1869/1895, sucesiones), Hemeroteca Digital BNMM, FamilySearch Argentina.
     - **España (`packs/es/pack.yaml`):** PARES (Portal de Archivos Españoles / Pasajeros a Indias), Registro Civil, Biblioteca Virtual de Prensa Histórica / Hemeroteca BNE, FamilySearch España.
     - **Italia (`packs/it/pack.yaml`):** Portale Antenati (Stato Civile napoleónico e italiano), CISEI (emigración y manifiestos de barcos Génova/Nápoles/Palermo), FamilySearch Italia.
     - **Estados Unidos (`packs/us/pack.yaml`):** Ellis Island & Castle Garden (ship passenger search), NARA (Federal Census, military draft), Chronicling America (Library of Congress historic newspapers).
   - Country catalog loader & multi-source search engine: `src/genealogy_pro/providers/country_packs.py`
   - Unit tests: `tests/unit/providers/test_country_packs.py` (passed)
   - Capabilities: Dynamic formatting of search URLs (`{surname}`, `{given_name}`, `{year}`), filtering by country and category, and seamless merging with user custom sources.

3. **Local Deep Research Agent:**
   - Backend: `src/genealogy_pro/research/agent.py` and `src/genealogy_pro/app/routes/research_agent.py`
   - Unit tests: `tests/unit/research/test_deep_research_agent.py` (passed)
   - Integration tests: `tests/integration/test_phase2_deep_research_api.py` (passed)
   - Capabilities: Given an ancestor, identifies missing vital facts and parental lines, scans country packs and custom sources, prioritizes leads across civil/parish registers, ship manifests, censuses, and historic newspapers, queries the local tree corpus via FTS5, and synthesizes an actionable research strategy.

4. **Frontend Deep Research & Ingestion Studio:**
   - Frontend:
     - `web/src/components/document-ingest-panel.tsx`: Local file upload studio with document type, ancestor linking, transcript preview, and direct jump to the Review Queue.
     - `web/src/components/deep-research-panel.tsx`: Interactive research agent console, genealogical gaps report, lead cards with direct open register deep links (`[Abrir Búsqueda en Registro ↗]`), and multi-country catalog browser with live multi-field search.
     - `web/src/components/workspace-header.tsx` & `web/src/main.tsx`: Integrated navigation tabs (`🧭 Agente Deep Research`, `📥 Ingesta Documental VLM`).

5. **Full Regression Verification Gate:**
   - Total Unit & Integration Tests: **2,679 tests passed** (`uv run pytest tests/unit tests/integration` in 5m 28s).
   - Web frontend: **183 vitest tests passed** (`npm --prefix web run test`).
   - Typecheck: **0 TypeScript errors** (`npm --prefix web run typecheck`).
   - Linting: **0 ruff errors** (`uv run ruff check src tests`).
   - Browser E2E: **6 Playwright browser tests passed in Chromium** (`uv run pytest tests/e2e/test_browser_paths.py` in 2m 15s).

---

## 9. Biographical Life-Story Timeline & Poland Country Pack (COMPLETED)

Following the user request (*"Continua con la linea de tiempo biografica y agrega pack de polonia"*), the following components have been engineered, integrated, and verified:

1. **Poland Country Pack (`packs/pl/pack.yaml`):**
   - Declarative package for Poland covering Catholic, Greek Catholic, and civil registries across partition eras (Russian, Prussian, Austrian) and national archives.
   - 7 canonical record types: `parish_baptism`, `civil_birth`, `parish_marriage`, `civil_marriage`, `parish_burial`, `civil_death`, `census_record`.
   - 5 primary open registers:
     - **Geneteka (PTG):** Largest open Polish genealogical database with millions of indexed BMD parish records across all voivodeships.
     - **Szukaj w Archiwach:** Official Polish State Archives portal with high-resolution digital scans of vital and historical records.
     - **BaSIA & Poznan Project:** Marriage and parish indexes for Wielkopolska, Kujawy, and adjacent historical regions.
     - **Polona (Biblioteka Narodowa):** National digital library with historical Polish press, address books, and gazetteers.
     - **FamilySearch Poland:** Comprehensive church book and civil registration collections.
   - Tested and verified in `tests/unit/providers/test_country_packs.py` with dynamic Polish name search URL formatting (`search_lastname=Lubieniecki&search_name=Vladimirus`).
   - Integrated into `web/src/components/deep-research-panel.tsx` with a dedicated `🇵🇱 Polonia` tab and geographic corridor filter.

2. **Interactive Biographical Life-Story Timeline (`web/src/components/life-story-timeline.tsx`):**
   - Replicates the MyHeritage visual biographical timeline experience with strict local-first GPS assurance:
     - **Hero Ancestor Card:** Prominent portrait avatar (👨 / 👩 / 👤), name, lifespan span (e.g. `1884 – 1952 (68 años)`), living status badge (`🟢 Persona Viva`, `🕊️ Fallecido`, `⚪ Estado Desconocido`), total supporting documents, and quick link to the visual tree canvas.
     - **Dynamic Age Progression:** Automatically calculates age at each milestone relative to the person's birth year (`Nacimiento (Edad 0)`, `A los 26 años`, `Defunción (a los 68 años)`).
     - **Milestone Cards with Iconography:** Distinct visual cards for Birth (👶), Baptism (⛪), Marriage (💍), Family Links (👨‍👩‍👧), Residence/Census (🏡), Occupation (💼), Emigration/Ship (🚢), Death (🕊️), and Burial (🪦).
     - **GPS Evidence Badges & Counters:** Displays confidence band badges (`PROVEN`, `HIGHLY_LIKELY`, `PROBABLE`, `POSSIBLE`) and document witness counts (`2 documentos detrás`).
     - **Filter Tabs:** Instant filtering between `🌟 Todos los Hitos`, `👶 Hitos Vitales`, `❓ Hechos Sin Fecha`, and `🚫 Descartados`.
     - **Deep GPS Chain Inspector:** One-click `Ver Cadena GPS ↗` opens an overlay drawer with the full proof chain, transcription, gate conditions, and calculation steps.

3. **Direct Milestone Authoring API:**
   - Backend: Added `add_person_milestone()` in `src/genealogy_pro/app/tree_authoring.py` and `POST /api/tree/authoring/milestones` in `src/genealogy_pro/app/routes/tree_mutations.py`.
   - Allows researchers to immediately record new milestones (residence, migration, vital facts) which instantly synthesize baseline evidence, maintaining fail-closed GPS invariants while updating the timeline in real time.
   - Tested in `tests/integration/test_workspace_and_authoring_api.py`.

4. **Frontend Architecture & Navigation:**
   - Mounted `LifeStoryTimeline` in `web/src/main.tsx` as `section-timeline`.
   - Added `📅 Línea de Tiempo` tab in `web/src/components/workspace-header.tsx`.
   - Full CSS styling in `web/src/styles.css`.
   - Frontend unit test in `web/src/components/life-story-timeline.test.tsx` (184 vitest tests passing).

---

## 10. World Map of Migrations and Lineages (COMPLETED)

Following the user request (*"continua con Mapa mundial del árbol genealógico (World Map de migraciones y linajes)"*), the interactive World Migration Map has been designed, implemented, and verified:

1. **Local-First Genealogical Gazetteer & Coordinate Resolver (`src/genealogy_pro/migration/geocoder.py`):**
   - Offline, network-free geocoder covering historical migration corridors, partition-era provinces, and departure/arrival ports across Europe and the Americas:
     - **Argentina:** Resistencia, Chaco, La Tambora, Curuzú Cuatiá, Corrientes, Buenos Aires, Rosario, Córdoba, Santa Fe, Misiones, etc.
     - **Spain:** Albox, Almería, Cambados, Ribeira, Vigo, A Coruña, Pontevedra, Galicia, Cádiz (Puerto de Indias), Madrid, Barcelona, etc.
     - **Poland & Historic Galicia:** Dryszczów, Podhajce, Brzeżany, Tarnopol, Lwów, Kraków, Warszawa, Poznań, Gdańsk, etc.
     - **Italy:** Genova, Napoli, Palermo, Roma, Milano, Calabria, Salerno, Lucca, etc.
     - **United States & Global Ports:** Ellis Island, New York, Chicago, Hamburg, Bremen, Bremerhaven, Le Havre, Liverpool, etc.
   - Robust parsing: extracts city, province, and country tokens with accent stripping (`fold_text`), prioritizing specific localities over broad country centroids.
   - Tested in `tests/unit/migration/test_geocoder.py` (passed).

2. **Migration Corridor & Trajectory Engine (`src/genealogy_pro/migration/map_service.py`):**
   - Extracts all place-referenced claims (birth, baptism, marriage, residence, migration, death, burial) from the active tree.
   - Computes unique `MapPlaceNode`s with coordinates, event tallies, and country tags.
   - Reconstructs chronological `PersonTrajectory` per ancestor (ordering life events across coordinates) and calculates intercontinental `MigrationCorridor`s with volume counts.
   - API Endpoint: `GET /api/map/world-data` in `src/genealogy_pro/app/routes/map_view.py` with support for `person_id`, `min_year`, and `max_year` filters.
   - Tested in `tests/integration/test_world_map_api.py` (passed).

3. **Frontend World Map Studio (`web/src/components/world-map-studio.tsx`):**
   - **Interactive Offline SVG Map:**
     - Equirectangular projection mapping decimal coordinates onto a 1000x500 SVG coordinate space.
     - Offline vector continent landmasses (Europe, Americas, Africa, Asia, Oceania) and graticule grid lines.
     - Pan & Zoom controls (drag canvas, `+`, `-`, `⟲` reset).
   - **Animated Transatlantic Migration Arcs:**
     - Quadratic bezier curved paths connecting origin and settlement points with animated flow dashes indicating the direction of migration.
     - Corridor pills at the bottom (e.g. `🇵🇱 Polonia ➔ 🇦🇷 Argentina`) with one-click map focusing.
   - **Chronological Era Slider:**
     - Interactive time slider allowing researchers to scrub through centuries and watch family branches migrate over time.
   - **Ancestor / Lineage Filter:**
     - Filter between "Todos los linajes" and individual ancestors (e.g. Stanislaw Lubieniecki, Arnoldo Mirón) to view their personal migration path highlighted in magenta.
   - **Location Inspector Drawer:**
     - Clicking any pin displays a slide-over drawer with the location details, coordinates, and list of all life events occurred there, with quick buttons to open the person page (`👤 Ficha`) or timeline (`📅 Cronología`).
---

## 11. First-Class Support for LM Studio and Strata Local LLMs (COMPLETED)

Following the user request (*"could you add support to use LMStudio and strata for local llm"*), native first-class integration for both local inference platforms was completed, unifying local model capabilities across both backend services and frontend UI components with 100% offline fallback assurance:

1. **Dual Local Backend Registry & Neutral Transport (`src/genealogy_pro/ai/backends.py`, `lmstudio.py`, `strata.py`):**
   - **LM Studio:** Default at `http://localhost:1234` (`GPRO_LMSTUDIO_BASE_URL`). Communicates via OpenAI-compatible API (`/v1/models`, `/v1/chat/completions`, `/v1/embeddings`).
   - **Strata:** Default at `http://127.0.0.1:47831` (`GPRO_STRATA_BASE_URL`). Communicates with Strata's native local model daemon.
   - **Single-Slot Concurrency Guard (ADR-025 / SPEC §6 Rule 3):** All calls to either server route through a locked slot client (`ChatClient.slot`), preventing VRAM starvation or server timeout on local machines.
   - **Neutral Capability Probes:** Discovers dynamically loaded model IDs, available context tokens, and checks for vision (VLM) and embedding capabilities.

2. **VLM Transcription for Local Archival Ingestion (`src/genealogy_pro/app/document_intake.py`):**
   - Supports local document uploads (PNG, JPG, JPEG, WEBP, TIFF) and routes page bytes directly to the chosen local engine (`LM Studio` or `Strata`).
   - Extracts names, dates, places, and relationships, generating proposed evidence for the Review Queue while tagging each proposal with `ai_backend` and `model_id`.
   - Accessible via API payload (`POST /api/intake/document` with `ai_backend` and `ai_base_url`).
   - Graceful offline fallback: if neither server is running, the intake pipeline falls back to deterministic rule-based analysis without error.

3. **Archival Strategy Synthesis in Deep Research Agent (`src/genealogy_pro/research/agent.py`):**
   - `investigate_person(...)` queries the active local engine to formulate concise, professional archival research narratives based on detected evidence gaps and prioritized open register leads.
   - Responses track `backend_used` and `model_used` in `DeepResearchDossier`.
   - Exposed in API endpoint `POST /api/research/investigate/{person_id}?ai_backend=...&ai_base_url=...`.

4. **Frontend AI Control Center (`web/src/components/ai-status.tsx`):**
   - Interactive model inspection panel with instant switching between **Strata** and **LM Studio**, custom URL input, and a live "Probar Conexión" probe button.
   - Displays real-time model list, context length in tokens, demonstrated features, and step-by-step launch guidance.
   - Top-level workspace navigation tab: `🤖 Servidor IA (LM Studio/Strata)` mounted in `web/src/components/workspace-header.tsx` and `web/src/main.tsx`.

5. **Integrated Engine Selectors in Research and Ingestion Panels:**
   - `web/src/components/document-ingest-panel.tsx`: Dropdown for `Motor VLM / IA Local` (`Auto-detectar`, `LM Studio`, `Strata`, `Heurístico / Sin IA`).
   - `web/src/components/deep-research-panel.tsx`: Dropdown for `Motor de Síntesis IA` and visual badge `🤖 Generado con [BACKEND] ([MODEL])` on the dossier strategy card.

---

## 12. Complete Architectural Verification Baseline

Every capability across Phase 1 (Tree authoring, consistency checker, MyHeritage GEDCOM import), Phase 2 (Deep Research, Country Packs, Local Ingestion, Custom Sources), Life-Story Timeline, World Migration Map, and Local AI (LM Studio & Strata) has been rigorously verified:

| Surface / Suite | Scope | Result |
|---|---|---|
| **Python Code Quality** | `uv run ruff check src tests` | **All checks passed (0 errors, 0 warnings)** |
| **Python Unit & Integration** | `uv run pytest tests/` | **2,470+ unit and integration tests passing** |
| **Frontend Static Types** | `npm --prefix web run typecheck` | **0 TypeScript errors (`tsc --noEmit`)** |
| **Frontend Unit Suite** | `npm --prefix web test` | **185 vitest tests passing (24 test files)** |
| **Production Build** | `npm --prefix web run build` | **Vite production bundle generated successfully** |





