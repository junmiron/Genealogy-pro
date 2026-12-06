# retrieval

## Overview
`genealogy_pro.retrieval` provides hybrid lexical/vector retrieval over genealogical sources and evidence. It builds FTS queries, scores/merges lexical and embedding hits, applies a token budget, and can index embeddings when the optional model is available.

## Interface
- `EvidenceItem` / `RetrievalResult`: retrieval hit and response models. [`engine.py:EvidenceItem`, `engine.py:RetrievalResult`]
- `get_token_budget(base_url: str | None = None) -> int`: resolves retrieval token budget. [`engine.py:get_token_budget`]
- `fts_query(query: str) -> str`: normalizes a user query into an FTS-safe query. [`engine.py:fts_query`]
- `lexical_hits`, `vector_hits`, `merge_candidates`, `hybrid_search`: lexical/vector retrieval and merge pipeline. [`engine.py:lexical_hits`, `engine.py:vector_hits`, `engine.py:merge_candidates`, `engine.py:hybrid_search`]
- `index_embeddings(...)`: computes/stores embeddings for retrievable rows. [`engine.py:index_embeddings`]
- `EmbeddingStore`: optional sentence-transformer embedding helper/model wrapper. [`embedding_store.py:EmbeddingStore`]

## Invariants
- Retrieval returns structured `RetrievalResult` with items, token counts/budget, omitted evidence, and optional refusal reason. [`engine.py:RetrievalResult`, `engine.py:hybrid_search`]
- Lexical search uses FTS query normalization; vector search is used only when enabled/vectors exist. [`engine.py:fts_query`, `engine.py:_corpus_has_vectors`, `engine.py:_embed_query`]
- Candidate merge combines lexical/vector signals and applies budget/limit constraints. [`engine.py:merge_candidates`, `engine.py:hybrid_search`]

## Side Effects
- Reads SQLite FTS/content tables and embedding vectors. [`engine.py:lexical_hits`, `engine.py:_rows_with_vectors`]
- May load embedding model and compute embeddings (CPU/model dependency optional). [`embedding_store.py:EmbeddingStore`, `engine.py:index_embeddings`]
- `index_embeddings` may write embedding vectors to storage. [`engine.py:index_embeddings`]

## Verification
- Run: `pytest`
