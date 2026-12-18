# Design

## Context

`EmbeddingStore` ([`src/genealogy_pro/retrieval/embedding_store.py`](../../../src/genealogy_pro/retrieval/embedding_store.py)) wraps the optional sentence-transformers model; the import stays inside `_model_class()` so the app runs without the extra. `engine._embed_query` embeds the search question, `engine.index_embeddings` embeds source and evidence text into BLOB columns, and `EmbeddingStore.bytes_to_array` reads them back with `DEFAULT_DIM = 384`. `_cosine_similarity` returns 0 when widths differ, so vectors from two models already fail safe instead of comparing nonsense. The spike (`.scratch/reports/embedding_spike.md`) measured `multilingual-e5-small` and `granite-embedding-278m-multilingual` ahead of `bge-m3` on quality per cost, and the current MiniLM remains a solid middle.

## Goals / Non-Goals

**Goals:** one load chain with a documented order; role-aware embedding text; a usable 768-dim fallback; a way to move an existing library to the loaded model.

**Non-Goals:** storing which model produced each row; per-row model metadata; changing the lexical half; changing the optional-extra behavior; choosing a model by quality at runtime.

## Decisions

- **One descriptor per candidate.** `_EmbeddingModel(name, query_prefix, passage_prefix)`; `MODEL_CANDIDATES` holds the three in order, and `DEFAULT_MODEL = MODEL_CANDIDATES[0].name` keeps the CLI's existing output meaningful.
- **Fallback on any constructor exception.** The first model that loads wins; when none loads, `_model` stays `None` and `embed` raises the existing RuntimeError naming the `retrieval` extra.
- **Role is a call-site fact.** `embed(text, role="passage")`; `_embed_query` passes `"query"`, `index_embeddings` keeps the default. Prefixes come from the loaded descriptor, so a non-E5 fallback embeds plain text.
- **Width is inferred from the bytes when no dim is given.** `bytes_to_array(raw, dim=None)` reads `len(raw) // 4`; a caller that passes a dim keeps the mismatch check.
- **Re-index is explicit.** `index_embeddings(..., reindex=False)`; when true, both embedding columns are set to NULL in the same transaction before filling. The CLI flag is `--reindex`; the default leaves existing rows alone, as today.

## Risks / Trade-offs

- **Existing rows were made by another model.** Comparing different widths already returns 0, and `--reindex` replaces them; the CLI prints which model was loaded.
- **The granite fallback doubles row size.** It applies only when the first two cannot load.
- **A renamed E5 model would silently lose its prefixes.** The prefix table is keyed by the descriptor, not matched from the id at call time.
- **A fallback could hide a broken primary.** `gpro retrieval index` prints the model actually loaded.

## Migration Plan

No schema change. Existing databases keep working with their current vectors; when the loaded model's width differs, vector scores are 0 until `gpro retrieval index --reindex` runs.

## Detailed Implementation Plan

**Target files:** `src/genealogy_pro/retrieval/embedding_store.py`, `src/genealogy_pro/retrieval/engine.py`, `src/genealogy_pro/app/retrieval_commands.py`, `tests/unit/retrieval/test_embedding_store_coverage.py`, `tests/integration/test_retrieval_engine.py`.

1. In `embedding_store.py`, add the frozen `_EmbeddingModel` descriptor and `MODEL_CANDIDATES` (e5-small with `query: `/`passage: `, MiniLM plain, granite plain); set `DEFAULT_MODEL` to the first name. In `__init__`, walk the chain inside one `try` per candidate and keep the first that constructs, storing `self.model_name`, `self.dim` (from `get_sentence_embedding_dimension`) and `self._prefixes`. `embed(text, role="passage")` prepends the descriptor's prefix for that role. `bytes_to_array(embedding_bytes, dim=None)` infers `len // 4` when `dim` is `None`.
2. In `engine.py`, `_embed_query` creates one `EmbeddingStore`, calls `embed(query, role="query")` and reads back with `store.dim`. `index_embeddings(..., reindex=False)` runs `UPDATE source SET embedding = NULL` and `UPDATE evidence SET embedding = NULL` in the same transaction when `reindex` is true, before filling.
3. In `retrieval_commands.py`, add `--reindex` to the index parser, pass it to `index_embeddings`, and print the loaded store's `model_name` in the JSON note.
4. Tests: the chain falls back when the first constructor raises; an E5 descriptor prefixes query and passage while a plain descriptor does not; `bytes_to_array` infers a 768-dim width; `--reindex` clears and refills existing rows; the CLI flag reaches the engine.
5. Verify: `uv run pytest tests/unit/retrieval tests/integration/test_retrieval_engine.py tests/integration/test_graphrag_api.py` exits 0; `uv run python scripts/gate.py --full` exits 0; `openspec validate switch-default-embedding-model --strict` exits 0.
