# Proposal

## Why

The CPU embedding model is a single hard-coded default (`paraphrase-multilingual-MiniLM-L12-v2`), with no fallback: an offline machine or a missing cache silently loses the vector half. A spike on a real multilingual record page and on curated sentences ranked `multilingual-e5-small` first or tied-first at 384 dimensions, with the current MiniLM and `granite-embedding-278m-multilingual` as the next quality/cost points.

## What Changes

- The embedding store tries a candidate chain in order and uses the first model that loads: `multilingual-e5-small`, then `paraphrase-multilingual-MiniLM-L12-v2`, then `granite-embedding-278m-multilingual`.
- Embedding text is role-aware: an E5 model gets `query: ` for a search query and `passage: ` for a stored document; other models embed plain text.
- A stored vector is read at the width its bytes hold instead of a fixed 384, so the 768-dim fallback is usable.
- `gpro retrieval index --reindex` re-embeds rows that already carry a vector, so an existing library can move to a new model instead of comparing vectors of different widths (which the cosine already treats as no match).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `graphrag-retrieval`: the embedding model comes from a fallback chain, embeddings are role-aware, and vectors can be replaced by a re-index.

## Impact

- `src/genealogy_pro/retrieval/embedding_store.py`, `src/genealogy_pro/retrieval/engine.py`, `src/genealogy_pro/app/retrieval_commands.py`
- `tests/unit/retrieval/test_embedding_store_coverage.py`, `tests/integration/test_retrieval_engine.py`, `tests/integration/test_graphrag_api.py`
- No new dependency: the `retrieval` extra is unchanged; the extra models are downloaded on first use.
