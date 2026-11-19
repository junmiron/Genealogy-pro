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
from typing import Any

import numpy as np

#: One text in, one vector of float32 bytes out — the form the BLOB column stores.
EmbeddingFunc = Callable[[str], bytes]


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
    """Load an embedding model on demand (CPU only)."""

    DEFAULT_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    DEFAULT_DIM: int = 384

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self.model_name = model_name
        self._model: Any = None
        model_class = _model_class()
        if model_class is None:
            return
        self._model = model_class(model_name, device="cpu")

    def embed(self, text: str) -> bytes:
        """The embedding of *text* as raw float32 bytes, ready for a BLOB column."""
        if self._model is None:
            raise RuntimeError(
                "sentence-transformers is not installed; install the `retrieval` extra "
                "to enable vector search"
            )
        vec = self._model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
        # Explicit conversion, not `vec.astype(...)`: the model hands back whatever numpy shape it
        # likes, and the column contract is float32 bytes whatever the shape was.
        data: bytes = np.asarray(vec, dtype=np.float32).tobytes()
        return data

    @staticmethod
    def bytes_to_array(embedding_bytes: bytes | None, dim: int = DEFAULT_DIM) -> np.ndarray | None:
        """Turn a stored embedding blob back into a numpy array."""
        if embedding_bytes is None:
            return None
        arr = np.frombuffer(embedding_bytes, dtype=np.float32)
        if arr.shape[0] != dim:
            return None
        return arr


__all__ = ["EmbeddingFunc", "EmbeddingStore"]
