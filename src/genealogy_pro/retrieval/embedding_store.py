"""Optional CPU embedding store (ADR-034).

The model loads on demand, and only when a search has vectors to compare against or a researcher has
asked for them to be computed. Two reasons the import of ``sentence_transformers`` lives inside a
function instead of at the top of this file:

* It is optional. Without the ``retrieval`` extra everything below still exists and says so in one
  sentence, rather than failing at import time.
* It is heavy. Importing it pulls a torch runtime, which would put seconds on every ``gpro``
  invocation — including ``gpro tree`` — for a capability most commands never touch.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

#: One text in, one vector of float32 bytes out — the form the BLOB column stores.
EmbeddingFunc = Callable[[str], bytes]


@dataclass(frozen=True, slots=True)
class _EmbeddingModel:
    """One candidate model and the text conventions it documents."""

    name: str
    query_prefix: str = ""
    passage_prefix: str = ""


#: Tried in order; the first that loads wins. E5 led the real-record-page spike, the older MiniLM
#: is the multilingual middle, and granite is the last resort (see the spike in .scratch/reports).
MODEL_CANDIDATES: tuple[_EmbeddingModel, ...] = (
    _EmbeddingModel(
        "intfloat/multilingual-e5-small", query_prefix="query: ", passage_prefix="passage: "
    ),
    _EmbeddingModel("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
    _EmbeddingModel("ibm-granite/granite-embedding-278m-multilingual"),
)


def _candidate(model_name: str) -> _EmbeddingModel:
    """The descriptor for a named model: its documented prefixes when it is a known candidate."""
    for candidate in MODEL_CANDIDATES:
        if candidate.name == model_name:
            return candidate
    return _EmbeddingModel(model_name)


def _model_class() -> Any:  # noqa: ANN401 - the class exists only when the optional extra does
    """The sentence-transformers class, or None when the optional extra is absent.

    ``Any`` rather than the class: that type exists only when the package does, and annotating with
    it would leave this module import-clean on one machine and broken on another.
    """
    try:
        from sentence_transformers import SentenceTransformer  # noqa: PLC0415 - heavy, so deferred
    except ImportError:
        return None
    return SentenceTransformer


class EmbeddingStore:
    """Load the first embedding model that works, on demand (CPU only)."""

    DEFAULT_MODEL: str = MODEL_CANDIDATES[0].name
    DEFAULT_DIM: int = 384

    def __init__(self, model_name: str | None = None) -> None:
        self._model: Any = None
        self.model_name = model_name or self.DEFAULT_MODEL
        self.dim = self.DEFAULT_DIM
        self._prefixes = MODEL_CANDIDATES[0]
        model_class = _model_class()
        if model_class is None:
            return
        candidates = MODEL_CANDIDATES if model_name is None else (_candidate(model_name),)
        for candidate in candidates:
            try:
                model = model_class(candidate.name, device="cpu")
            except Exception:  # the next candidate is the fallback; the last one leaves _model None
                continue
            self._model = model
            self.model_name = candidate.name
            self._prefixes = candidate
            dimension = getattr(model, "get_embedding_dimension", None) or getattr(
                model, "get_sentence_embedding_dimension", None
            )
            self.dim = int(dimension()) if dimension is not None else self.DEFAULT_DIM
            return

    def embed(self, text: str, *, role: str = "passage") -> bytes:
        """The embedding of *text* as raw float32 bytes, ready for a BLOB column.

        ``role`` selects the text convention the loaded model documents: a search query and a
        stored passage are not the same input for models such as E5.
        """
        if self._model is None:
            raise RuntimeError(
                "sentence-transformers is not installed; install the `retrieval` extra "
                "to enable vector search"
            )
        prefix = self._prefixes.query_prefix if role == "query" else self._prefixes.passage_prefix
        vec = self._model.encode(prefix + text, convert_to_numpy=True, normalize_embeddings=True)
        # Explicit conversion, not `vec.astype(...)`: the model hands back whatever numpy shape it
        # likes, and the column contract is float32 bytes whatever the shape was.
        data: bytes = np.asarray(vec, dtype=np.float32).tobytes()
        return data

    @staticmethod
    def bytes_to_array(embedding_bytes: bytes | None, dim: int | None = None) -> np.ndarray | None:
        """Turn a stored embedding blob back into a numpy array, at its own width by default.

        Bytes that are not a whole number of float32 values are not an embedding and are
        skipped; an explicit ``dim`` still rejects a vector of another width.
        """
        if embedding_bytes is None or len(embedding_bytes) % 4:
            return None
        arr = np.frombuffer(embedding_bytes, dtype=np.float32)
        if dim is not None and arr.shape[0] != dim:
            return None
        return arr


__all__ = ["MODEL_CANDIDATES", "EmbeddingFunc", "EmbeddingStore"]
