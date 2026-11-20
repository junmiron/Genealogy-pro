"""Additional coverage for retrieval/embedding_store.py guard clauses (SPEC §11 floor)."""

from __future__ import annotations

import pytest

from genealogy_pro.retrieval.embedding_store import EmbeddingStore


def test_model_class_import_fails(monkeypatch):
    import importlib  # noqa: PLC0415
    import sys  # noqa: PLC0415

    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    importlib.reload(mod)
    assert mod._model_class() is None
    if "sentence_transformers" in sys.modules and sys.modules["sentence_transformers"] is None:
        del sys.modules["sentence_transformers"]
    importlib.reload(mod)


def test_bytes_to_array_none_returns_none():
    assert EmbeddingStore.bytes_to_array(None) is None


def test_bytes_to_array_wrong_dim_returns_none():
    import numpy as np  # noqa: PLC0415

    data = np.zeros(10, dtype="float32").tobytes()
    assert EmbeddingStore.bytes_to_array(data, dim=384) is None


def test_bytes_to_array_correct_dim_returns_array():
    import numpy as np  # noqa: PLC0415

    data = np.zeros(384, dtype="float32").tobytes()
    result = EmbeddingStore.bytes_to_array(data, dim=384)
    assert result is not None
    assert result.shape[0] == 384


def test_embed_raises_when_model_not_loaded():
    store = EmbeddingStore.__new__(EmbeddingStore)
    store.model_name = "test"
    store._model = None
    with pytest.raises(RuntimeError, match="sentence-transformers is not installed"):
        store.embed("hello")


def test_model_class_none_skips_loading(monkeypatch):
    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    monkeypatch.setattr(mod, "_model_class", lambda: None)
    store = mod.EmbeddingStore()
    assert store._model is None


def test_model_class_present_loads(monkeypatch):
    class FakeModel:
        def __init__(self, name, device="cpu"):
            self.name = name

        def encode(self, text, convert_to_numpy=True, normalize_embeddings=True):
            import numpy as np  # noqa: PLC0415

            return np.zeros(384, dtype="float32")

    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    monkeypatch.setattr(mod, "_model_class", lambda: FakeModel)
    store = mod.EmbeddingStore()
    assert store._model is not None
    result = store.embed("hello")
    assert len(result) == 384 * 4
