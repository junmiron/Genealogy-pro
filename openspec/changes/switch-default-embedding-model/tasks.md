# Tasks

## 1. Chain, roles and width

- [x] 1.1 Add the `_EmbeddingModel` descriptor and `MODEL_CANDIDATES`; load the first candidate that constructs and keep its dim and prefixes.
  - 2026-12-18: `EmbeddingStore.__init__` walks the chain; `DEFAULT_MODEL` is the first name.
- [x] 1.2 Make `embed` role-aware and `bytes_to_array` width-inferring; use `role="query"` and the store's dim in `_embed_query`.
  - 2026-12-18: `embed(text, role="passage")`; `bytes_to_array(raw, dim=None)` infers `len // 4` and rejects bytes that are not whole float32 values.
- [x] 1.3 Unit tests: chain fallback, E5 prefixes vs plain, 768-dim read-back.
  - 2026-12-18: `uv run pytest tests/unit/retrieval -q` exit 0.

## 2. Re-index

- [x] 2.1 Add `reindex` to `index_embeddings` (clear both embedding columns first) and `--reindex` to `gpro retrieval index`; print the loaded model name.
  - 2026-12-18: `UPDATE source SET embedding = NULL` and the evidence column run before filling when `reindex` is true; the CLI prints `store.model_name`.
- [x] 2.2 Integration test: an existing 384-dim vector is replaced after a re-index with a stub 768-dim model.
  - 2026-12-18: `test_a_reindex_replaces_the_vectors_another_model_wrote` in `tests/integration/test_retrieval_engine.py`.

## 3. Verification

- [x] 3.1 Run `uv run pytest tests/unit/retrieval tests/integration/test_retrieval_engine.py tests/integration/test_graphrag_api.py`, `uv run python scripts/gate.py --full` and `openspec validate switch-default-embedding-model --strict`; report commands, exit codes and counts.
  - 2026-12-18: targeted run exit 0 (51 passed, plus the new chain cases); `uv run python scripts/gate.py --full` exit 0, GREEN, 353.1s: 2897 passed, every branch tier OK (`retrieval/, planner/` 107/110, 97.27%), overall 3602/3950 branches (91.19%), changelog gate 0 unsupported claims (`.scratch/reports/test/gate_full_embedding_chain2.txt`, record `20261218T155331Z.json`). `openspec validate switch-default-embedding-model --strict` exit 0, change is valid. An earlier gate run was RED on a timing-flaky graph test (passes alone) and the retrieval tier; the tier was closed with the new unit tests.
- [x] 3.2 Re-run the real-page spike with the new default to confirm the chain loads `multilingual-e5-small` and its prefixed embeddings.
  - 2026-12-18: `EmbeddingStore()` reports `intfloat/multilingual-e5-small`, dim 384, and both `role="query"` and default embeddings return 1536 bytes.

## Workflow follow-up

- Archive with the OpenSpec archive command after the gate passes.
