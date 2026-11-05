from __future__ import annotations

from typing import Protocol, runtime_checkable

import numpy as np

DEFAULT_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
# all-MiniLM-L6-v2 output size; confirmed after the model loads.
DEFAULT_EMBEDDING_DIMENSION = 384


def validate_texts(texts: object) -> list[str]:
    if not isinstance(texts, list):
        raise ValueError("texts must be a list of strings")  # noqa: TRY004
    for index, item in enumerate(texts):
        if not isinstance(item, str):
            raise ValueError(  # noqa: TRY004
                f"texts[{index}] must be a string, got {type(item).__name__}"
            )
    return texts


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    """Return a finite float32 matrix with unit-length rows (cosine-ready)."""
    data = np.asarray(matrix, dtype=np.float32)
    if data.ndim != 2:
        raise ValueError(f"embeddings must be 2-dimensional, got shape {data.shape}")
    data = np.nan_to_num(data, nan=0.0, posinf=0.0, neginf=0.0)
    if data.size == 0:
        return data.reshape(0, data.shape[1] if data.ndim == 2 else 0).astype(np.float32)

    norms = np.linalg.norm(data, axis=1, keepdims=True)
    norms = np.maximum(norms, 1e-12)
    return (data / norms).astype(np.float32, copy=False)


@runtime_checkable
class EmbeddingEncoder(Protocol):
    @property
    def dimension(self) -> int: ...

    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceTransformerEncoder:
    """Lazy MiniLM encoder. Chunks and queries use the same model and L2 norm."""

    def __init__(self, model_name: str = DEFAULT_MODEL_NAME) -> None:
        self.model_name = model_name
        self._model = None
        self._dimension = (
            DEFAULT_EMBEDDING_DIMENSION if model_name == DEFAULT_MODEL_NAME else None
        )

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self._load_model()
        assert self._dimension is not None
        return self._dimension

    def _load_model(self) -> None:
        if self._model is not None:
            return
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(self.model_name)
        dimension_fn = getattr(
            self._model, "get_embedding_dimension", self._model.get_sentence_embedding_dimension
        )
        self._dimension = int(dimension_fn())

    def encode(self, texts: list[str]) -> np.ndarray:
        validated = validate_texts(texts)
        if not validated:
            return np.zeros((0, self.dimension), dtype=np.float32)

        self._load_model()
        vectors = self._model.encode(
            validated,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return l2_normalize(np.asarray(vectors, dtype=np.float32))
