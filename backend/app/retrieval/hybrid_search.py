from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

from ..ingestion.chunker import TextChunk
from .bm25_retriever import BM25Result, BM25Retriever
from .search import SemanticSearch
from .vector_store import SearchResult

DEFAULT_RRF_K = 60


@dataclass(frozen=True)
class HybridSearchResult:
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str
    score: float
    semantic_rank: int | None
    bm25_rank: int | None
    semantic_score: float | None
    bm25_score: float | None


class HybridSearch:
    """Fuse dense and keyword rankings with Reciprocal Rank Fusion."""

    def __init__(
        self,
        semantic_search: SemanticSearch | None = None,
        bm25_retriever: BM25Retriever | None = None,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self._validate_rrf_k(rrf_k)
        self.semantic_search = semantic_search or SemanticSearch()
        self.bm25_retriever = bm25_retriever or BM25Retriever()
        self.rrf_k = rrf_k

    @staticmethod
    def _validate_rrf_k(rrf_k: int) -> None:
        if not isinstance(rrf_k, int) or isinstance(rrf_k, bool) or rrf_k < 1:
            raise ValueError(f"rrf_k must be a positive integer, got {rrf_k}")

    def index_chunks(self, chunks: list[TextChunk]) -> None:
        semantic_snapshot = self.semantic_search._snapshot()
        bm25_snapshot = self.bm25_retriever._snapshot()
        try:
            self.semantic_search.index_chunks(chunks)
            self.bm25_retriever.index_chunks(chunks)
        except Exception:
            self.semantic_search._restore(semantic_snapshot)
            self.bm25_retriever._restore(bm25_snapshot)
            raise

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        timing: dict[str, float] | None = None,
    ) -> list[HybridSearchResult]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError(f"top_k must be >= 1, got {top_k}")

        semantic_results = self.semantic_search.search(query, top_k, timing=timing)
        bm25_results = self.bm25_retriever.search(query, top_k, timing=timing)
        fusion_started = time.perf_counter()
        results = self.fuse_results(
            semantic_results,
            bm25_results,
            top_k=top_k,
            rrf_k=self.rrf_k,
        )
        if timing is not None:
            timing["fusion_ms"] = (time.perf_counter() - fusion_started) * 1000
        return results

    @classmethod
    def fuse_results(
        cls,
        semantic_results: Sequence[SearchResult],
        bm25_results: Sequence[BM25Result],
        *,
        top_k: int,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> list[HybridSearchResult]:
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError(f"top_k must be >= 1, got {top_k}")
        cls._validate_rrf_k(rrf_k)

        combined: dict[str, HybridSearchResult] = {}
        semantic_seen: set[str] = set()
        for rank, result in enumerate(semantic_results, start=1):
            if result.chunk_id in semantic_seen:
                continue
            semantic_seen.add(result.chunk_id)
            combined[result.chunk_id] = HybridSearchResult(
                document_id=result.document_id,
                filename=result.filename,
                page_number=result.page_number,
                chunk_id=result.chunk_id,
                text=result.text,
                score=1 / (rrf_k + rank),
                semantic_rank=rank,
                bm25_rank=None,
                semantic_score=result.score,
                bm25_score=None,
            )

        bm25_seen: set[str] = set()
        for rank, result in enumerate(bm25_results, start=1):
            if result.chunk_id in bm25_seen:
                continue
            bm25_seen.add(result.chunk_id)
            existing = combined.get(result.chunk_id)
            contribution = 1 / (rrf_k + rank)
            if existing is None:
                combined[result.chunk_id] = HybridSearchResult(
                    document_id=result.document_id,
                    filename=result.filename,
                    page_number=result.page_number,
                    chunk_id=result.chunk_id,
                    text=result.text,
                    score=contribution,
                    semantic_rank=None,
                    bm25_rank=rank,
                    semantic_score=None,
                    bm25_score=result.score,
                )
            else:
                combined[result.chunk_id] = HybridSearchResult(
                    document_id=existing.document_id,
                    filename=existing.filename,
                    page_number=existing.page_number,
                    chunk_id=existing.chunk_id,
                    text=existing.text,
                    score=existing.score + contribution,
                    semantic_rank=existing.semantic_rank,
                    bm25_rank=rank,
                    semantic_score=existing.semantic_score,
                    bm25_score=result.score,
                )

        return sorted(
            combined.values(),
            key=lambda result: (-result.score, result.chunk_id),
        )[:top_k]
