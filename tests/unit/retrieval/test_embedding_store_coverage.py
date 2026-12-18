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


def test_the_chain_falls_back_to_the_next_model(monkeypatch):
    attempts = []

    class PickyModel:
        def __init__(self, name, device="cpu"):
            attempts.append(name)
            if name != "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2":
                raise OSError("cannot load this one")

        def get_sentence_embedding_dimension(self):
            return 384

    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    monkeypatch.setattr(mod, "_model_class", lambda: PickyModel)
    store = mod.EmbeddingStore()
    assert store.model_name == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert attempts[0] == "intfloat/multilingual-e5-small"


def test_an_e5_model_gets_its_role_prefixes_and_others_do_not(monkeypatch):
    seen = []

    class EchoModel:
        def __init__(self, name, device="cpu"):
            pass

        def get_sentence_embedding_dimension(self):
            return 2

        def encode(self, text, convert_to_numpy=True, normalize_embeddings=True):
            import numpy as np  # noqa: PLC0415

            seen.append(text)
            return np.zeros(2, dtype="float32")

    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    monkeypatch.setattr(mod, "_model_class", lambda: EchoModel)
    e5 = mod.EmbeddingStore("intfloat/multilingual-e5-small")
    e5.embed("who?", role="query")
    e5.embed("a line")
    plain = mod.EmbeddingStore("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    plain.embed("who?", role="query")
    assert seen == ["query: who?", "passage: a line", "who?"]


def test_bytes_to_array_reads_the_stored_width_when_none_is_given():
    import numpy as np  # noqa: PLC0415

    data = np.zeros(768, dtype="float32").tobytes()
    inferred = EmbeddingStore.bytes_to_array(data)
    assert inferred is not None and inferred.shape == (768,)
    assert EmbeddingStore.bytes_to_array(data, dim=384) is None


def test_an_unknown_model_name_has_no_prefixes():
    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    candidate = mod._candidate("some/other-model")
    assert candidate.query_prefix == "" and candidate.passage_prefix == ""


def test_the_chain_exhausts_to_no_model(monkeypatch):
    class Broken:
        def __init__(self, name, device="cpu"):
            raise OSError("no model today")

    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    monkeypatch.setattr(mod, "_model_class", lambda: Broken)
    store = mod.EmbeddingStore()
    assert store._model is None
    assert store.model_name == mod.EmbeddingStore.DEFAULT_MODEL


def test_model_class_import_present_returns_it(monkeypatch):
    import sys  # noqa: PLC0415
    import types  # noqa: PLC0415

    import genealogy_pro.retrieval.embedding_store as mod  # noqa: PLC0415

    fake = types.ModuleType("sentence_transformers")
    fake.SentenceTransformer = object
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    assert mod._model_class() is object
