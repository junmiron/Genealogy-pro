# ADR-034: M4 GraphRAG Retrieval + Research Planner

**Status:** Draft (in progress)  
**Date:** 2026-11-18  
**Owner:** Genealogy Pro team  

---

## Context

M3 delivered archive connectors and an identity‑resolution merge‑candidate queue.  
M4 is the “ask‑questions” mode: users ask a research query, the system retrieves the
relevant evidence, packs it into a token‑limited package, and hands it to the loaded
Strata model.  The same layer also produces a deterministic research plan that the
user can follow, with gap detection and resumable sessions.

The requirement set for M4 is:

* Hybrid retrieval (lexical + vector) inside a **token budget** sized to the loaded
  Strata model.
* **Omitted‑evidence disclosure** when the budget forces a cut.
* A **refuse‑to‑answer gate** when no evidence meets the threshold.
* A **deterministic research planner** that turns a research question into a
  graph‑of‑tasks, detects gaps, and can be paused/resumed.

No design document for M4 exists yet, so this ADR records the decision.

---

## Decision

### Retrieval architecture

* **Lexical index** – SQLite FTS5 virtual table (`source_fts`) built on the
  `source` and `evidence` tables.  Trigram tokenizer (`unicode61`) gives decent
  substring matching without extra dependencies.
* **Vector store** – Embeddings are stored as `BLOB` columns (float32) in the
  same `source` and `evidence` tables, so no external vector database is needed
  for v1.
* **Embedding model** – If the loaded Strata instance does **not** expose an
  `/v1/embeddings` endpoint (the current Strata shape does not), we load a
  **CPU‑only** sentence‑transformer model:
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
  (384‑dim) via the `sentence-transformers` library with `device='cpu'`.
  The model is optional at runtime: the retrieval layer degrades gracefully to
  lexical‑only search when embeddings are unavailable.
* **Hybrid scoring** – Combined score = `w_lex * bm25_score + w_vec * cosine`
  with `w_lex = 0.4`, `w_vec = 0.6`.  The weights are configurable via the
  retrieval config.
* **Token budgeting** – Approx. 1 token ≈ 4 characters.  The system walks the
  hybrid ranking, accumulating evidence text, until the remaining context of
  the loaded Strata model (from `/api/engine` → `ctx.length`) would be exceeded.
  The final evidence package keeps the highest‑scoring items; any cut is
  reported as `omitted_evidence: {count, reason}`.

### Refuse‑to‑answer gate

If either of the following holds, the retrieval layer returns a `REFUSED` verdict
with a human‑readable reason:

1. No source/evidence matches the query above a minimal score
   (`score < 0.2`).
2. The token budget cannot be satisfied with at least `MIN_EVIDENCE` items
   (default 3).

### Research planner

* Deterministic transformation from a `ResearchQuestion` to a `list[ResearchTask]`.
* No AI decision making – the planner uses keyword extraction, source‑type filters,
  date‑range hints, and a small rule set.
* Each task carries a `priority`, `required_evidence_type`, and a `budget_hint`
  (tokens for that step).  Tasks can be marked `done`, `blocked`, or `suspended`.
* Gap detection: after a batch of tasks is executed, the planner compares the
  evidence seen with the expected evidence types for the question and returns a
  `gap_report`.
* Sessions are persisted on disk (`.scratch/research_plans/<question_hash>.json`)
  so the user can resume after a restart.

### Integration with Strata

* The Strata client is unchanged (see `strata.py`).  We only read the model’s
  context length from `/api/engine`.
* The retrieval module never calls Strata; the answer‑generation step is the only
  place where the Strata chat endpoint is used.

### Dependencies (optional, CPU only)

| Package | Purpose | Reason |
|---------|---------|--------|
| `sentence-transformers` | CPU embedding model | Required for vector retrieval only; optional when Strata provides embeddings |
| `numpy` | Vector math | Already a transitive dep of `sentence-transformers` |
| `tqdm` | Progress display | Optional UI nicety |

No other new runtime dependencies are introduced.

---

## Consequences

* **Positive**
  * Fully local, offline‑capable retrieval path.
  * No external vector DB required for v1.
  * Graceful degradation: lexical‑only search when embeddings are missing.
  * Deterministic planner gives reproducible research plans.

* **Negative / risk**
  * Adding a heavy embedding library increases the runtime footprint.  We mitigate
    with optional loading and graceful lexical‑only fallback.
  * Cosine similarity over all stored vectors is O(N) per query.  For the initial
    corpus (a few thousand sources) this is acceptable; we will add a simple
    approximate nearest‑neighbour index later if needed.

* **Open items**
  * Exact token‑budget mapping (characters vs real tokens) – we will measure with
    the loaded Strata model after integration.
  * Weight tuning for `w_lex / w_vec` – default `0.4 / 0.6`, to be validated with
    the acceptance suite.

---

## Acceptance criteria (SPEC §14‑style)

1. `gpro retrieval query` returns a JSON with top‑N evidence items, a hybrid score,
   and a token‑budget footer.
2. The system refuses to answer when the minimal‑score or token‑budget conditions
   are not met.
3. Search results include `omitted_evidence: {count, reason}` when the budget cuts
   items.
4. A deterministic planner creates a task list for a sample question (e.g.
   “Find a baptism record for X in 1905 Galicia”).
5. The planner exposes a `gap_report` after simulated execution.
6. All code passes `ruff`, `mypy`, `pytest`, and the retrieval API is covered by
   the same SPEC §14 acceptance suite used for M1/M2 (with Strata shape for AI
   tests, LM Studio fixture ignored).
