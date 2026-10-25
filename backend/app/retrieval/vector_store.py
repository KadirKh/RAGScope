from __future__ import annotations

from dataclasses import dataclass

import faiss
import numpy as np

from ..ingestion.chunker import TextChunk
from .embeddings import l2_normalize


@dataclass(frozen=True)
class SearchResult:
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str
    score: float


class FaissVectorStore:
    """In-memory IndexFlatIP over L2-normalized vectors (cosine via inner product)."""

    def __init__(self, dimension: int) -> None:
        if dimension <= 0:
            raise ValueError(f"dimension must be a positive integer, got {dimension}")
        self.dimension = dimension
        self._index = faiss.IndexFlatIP(dimension)
        self._chunks: list[TextChunk] = []

    def __len__(self) -> int:
        return int(self._index.ntotal)

    def _snapshot(self) -> tuple[faiss.Index, list[TextChunk]]:
        return faiss.clone_index(self._index), list(self._chunks)

    def _restore(self, snapshot: tuple[faiss.Index, list[TextChunk]]) -> None:
        self._index, self._chunks = snapshot

    def _load(self, index: faiss.Index, chunks: list[TextChunk]) -> None:
        if index.d != self.dimension:
            raise ValueError(
                f"FAISS dimension {index.d} does not match index dimension {self.dimension}"
            )
        if index.ntotal != len(chunks):
            raise ValueError(
                f"FAISS vector count {index.ntotal} does not match chunks {len(chunks)}"
            )
        chunk_ids = [chunk.chunk_id for chunk in chunks]
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("FAISS chunk metadata contains duplicate chunk IDs")
        self._index = index
        self._chunks = list(chunks)

    def add(self, embeddings: np.ndarray, chunks: list[TextChunk]) -> None:
        if len(chunks) == 0:
            if np.asarray(embeddings).size != 0:
                raise ValueError("embeddings were provided without matching chunks")
            return

        matrix = np.asarray(embeddings, dtype=np.float32)
        if matrix.ndim != 2:
            raise ValueError(f"embeddings must be 2-dimensional, got shape {matrix.shape}")
        if matrix.shape[0] != len(chunks):
            raise ValueError(
                f"got {matrix.shape[0]} embeddings and {len(chunks)} chunks"
            )
        if matrix.shape[1] != self.dimension:
            raise ValueError(
                f"embedding dimension {matrix.shape[1]} does not match "
                f"index dimension {self.dimension}"
            )
        if not np.isfinite(matrix).all():
            raise ValueError("embeddings must contain only finite values")

        normalized = np.ascontiguousarray(l2_normalize(matrix))
        self._index.add(normalized)
        self._chunks.extend(chunks)

    def search(self, query_embedding: np.ndarray, top_k: int) -> list[SearchResult]:
        if top_k < 1:
            raise ValueError(f"top_k must be >= 1, got {top_k}")
        if self._index.ntotal == 0:
            return []

        query = np.asarray(query_embedding, dtype=np.float32)
        if query.ndim == 1:
            query = query.reshape(1, -1)
        if query.ndim != 2 or query.shape[0] != 1:
            raise ValueError(
                f"query embedding must have shape (1, {self.dimension}) "
                f"or ({self.dimension},), got {query.shape}"
            )
        if query.shape[1] != self.dimension:
            raise ValueError(
                f"query dimension {query.shape[1]} does not match "
                f"index dimension {self.dimension}"
            )

        query = np.ascontiguousarray(l2_normalize(query))
        k = min(top_k, int(self._index.ntotal))
        scores, indices = self._index.search(query, k)

        results: list[SearchResult] = []
        for score, index in zip(scores[0], indices[0], strict=True):
            if index < 0:
                continue
            chunk = self._chunks[int(index)]
            results.append(
                SearchResult(
                    document_id=chunk.document_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    score=float(score),
                )
            )
        return results
