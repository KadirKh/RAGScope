from __future__ import annotations

import re
import time
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from ..ingestion.chunker import TextChunk

_TOKEN_PATTERN = re.compile(r"\b\w+\b", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Lowercase text and keep contiguous Unicode word characters as tokens."""
    return _TOKEN_PATTERN.findall(text.lower())


@dataclass(frozen=True)
class BM25Result:
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str
    score: float


class BM25Retriever:
    """Keyword retrieval over TextChunk objects using BM25Okapi."""

    def __init__(self, chunks: list[TextChunk] | None = None) -> None:
        self._chunks: list[TextChunk] = []
        self._index: BM25Okapi | None = None
        if chunks:
            self.index_chunks(chunks)

    def __len__(self) -> int:
        return len(self._chunks)

    def _snapshot(self) -> tuple[list[TextChunk], BM25Okapi | None]:
        return list(self._chunks), self._index

    def _restore(self, snapshot: tuple[list[TextChunk], BM25Okapi | None]) -> None:
        self._chunks, self._index = snapshot

    def _replace_chunks(self, chunks: list[TextChunk]) -> None:
        self._chunks = list(chunks)
        self._index = (
            BM25Okapi([tokenize(chunk.text) for chunk in self._chunks])
            if self._chunks
            else None
        )

    def index_chunks(self, chunks: list[TextChunk]) -> None:
        self._chunks.extend(chunks)
        if self._chunks:
            self._index = BM25Okapi([tokenize(chunk.text) for chunk in self._chunks])

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        timing: dict[str, float] | None = None,
    ) -> list[BM25Result]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError(f"top_k must be >= 1, got {top_k}")
        if self._index is None:
            return []

        started = time.perf_counter()
        scores = self._index.get_scores(tokenize(query))
        ranked_indices = sorted(
            range(len(self._chunks)),
            key=lambda index: (-float(scores[index]), index),
        )[:top_k]
        results = [
            BM25Result(
                document_id=self._chunks[index].document_id,
                filename=self._chunks[index].filename,
                page_number=self._chunks[index].page_number,
                chunk_id=self._chunks[index].chunk_id,
                text=self._chunks[index].text,
                score=float(scores[index]),
            )
            for index in ranked_indices
        ]
        if timing is not None:
            timing["bm25_ms"] = (time.perf_counter() - started) * 1000
        return results
