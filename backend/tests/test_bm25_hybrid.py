from __future__ import annotations

from typing import ClassVar

import numpy as np
import pytest
from app.ingestion.chunker import TextChunk
from app.retrieval.bm25_retriever import BM25Result, BM25Retriever
from app.retrieval.hybrid_search import DEFAULT_RRF_K, HybridSearch
from app.retrieval.search import SemanticSearch
from app.retrieval.vector_store import SearchResult


def _chunk(chunk_id: str, text: str) -> TextChunk:
    return TextChunk("doc", "notes.pdf", 1, chunk_id, text)


class FakeEncoder:
    dimension = 3
    vectors: ClassVar[dict[str, list[float]]] = {
        "alpha": [1.0, 0.0, 0.0],
        "beta": [0.0, 1.0, 0.0],
    }

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(
            [self.vectors.get(text, [0.0, 0.0, 1.0]) for text in texts],
            dtype=np.float32,
        )


def test_bm25_ranks_keyword_match_and_preserves_metadata() -> None:
    retriever = BM25Retriever(
        [_chunk("a", "cats and dogs"), _chunk("b", "cats cats cats"), _chunk("c", "airplanes")]
    )

    results = retriever.search("CATS", top_k=2)

    assert [result.chunk_id for result in results] == ["b", "a"]
    assert results[0].document_id == "doc"
    assert results[0].filename == "notes.pdf"
    assert results[0].page_number == 1
    assert results[0].text == "cats cats cats"


def test_bm25_handles_empty_index_blank_queries_and_invalid_top_k() -> None:
    retriever = BM25Retriever()
    assert retriever.search("query") == []
    with pytest.raises(ValueError, match="non-empty"):
        retriever.search(" ")
    with pytest.raises(ValueError, match="top_k"):
        retriever.search("query", top_k=0)


def _semantic_result(chunk_id: str, score: float) -> SearchResult:
    return SearchResult("doc", "notes.pdf", 1, chunk_id, chunk_id, score)


def _bm25_result(chunk_id: str, score: float) -> BM25Result:
    return BM25Result("doc", "notes.pdf", 1, chunk_id, chunk_id, score)


def test_rrf_ranks_overlap_above_single_source_results() -> None:
    results = HybridSearch.fuse_results(
        [_semantic_result("a", 0.9), _semantic_result("b", 0.8)],
        [_bm25_result("b", 0.7), _bm25_result("c", 0.6)],
        top_k=3,
        rrf_k=60,
    )

    assert [result.chunk_id for result in results] == ["b", "a", "c"]
    assert results[0].semantic_rank == 2
    assert results[0].bm25_rank == 1
    assert results[0].score == pytest.approx(1 / 62 + 1 / 61)


def test_rrf_deduplicates_by_chunk_id_and_preserves_first_metadata() -> None:
    results = HybridSearch.fuse_results(
        [_semantic_result("same", 0.9)],
        [_bm25_result("same", 0.0)],
        top_k=5,
    )

    assert len(results) == 1
    assert results[0].chunk_id == "same"
    assert results[0].text == "same"
    assert results[0].semantic_score == 0.9
    assert results[0].bm25_score == pytest.approx(0.0)


def test_rrf_supports_one_empty_result_list_and_validates_parameters() -> None:
    results = HybridSearch.fuse_results([], [_bm25_result("b", 0.5)], top_k=1)
    assert [result.chunk_id for result in results] == ["b"]
    with pytest.raises(ValueError, match="top_k"):
        HybridSearch.fuse_results([], [], top_k=0)
    with pytest.raises(ValueError, match="rrf_k"):
        HybridSearch.fuse_results([], [], top_k=1, rrf_k=0)
    assert DEFAULT_RRF_K == 60


def test_hybrid_search_integrates_semantic_and_bm25_without_model_download() -> None:
    chunks = [_chunk("alpha", "alpha"), _chunk("beta", "beta")]
    semantic = SemanticSearch(encoder=FakeEncoder())
    hybrid = HybridSearch(semantic_search=semantic, bm25_retriever=BM25Retriever())
    hybrid.index_chunks(chunks)

    results = hybrid.search("alpha", top_k=2)

    assert [result.chunk_id for result in results] == ["alpha", "beta"]
    assert results[0].semantic_rank == 1
    assert results[0].bm25_rank == 1


def test_hybrid_indexing_rolls_back_dense_index_when_bm25_fails(monkeypatch) -> None:
    semantic = SemanticSearch(encoder=FakeEncoder())
    bm25 = BM25Retriever([_chunk("existing", "existing")])
    hybrid = HybridSearch(semantic_search=semantic, bm25_retriever=bm25)
    hybrid.index_chunks([_chunk("initial", "initial")])

    def fail_index(_: list[TextChunk]) -> None:
        raise RuntimeError("simulated BM25 failure")

    monkeypatch.setattr(bm25, "index_chunks", fail_index)

    with pytest.raises(RuntimeError, match="simulated BM25 failure"):
        hybrid.index_chunks([_chunk("new", "new")])

    assert len(semantic.store) == 1
    assert len(bm25) == 2
    assert semantic.store._chunks[0].chunk_id == "initial"
    assert bm25._chunks[0].chunk_id == "existing"
    assert bm25._chunks[1].chunk_id == "initial"


def test_hybrid_indexing_rolls_back_bm25_index_when_dense_fails(monkeypatch) -> None:
    semantic = SemanticSearch(encoder=FakeEncoder())
    bm25 = BM25Retriever([_chunk("existing", "existing")])
    hybrid = HybridSearch(semantic_search=semantic, bm25_retriever=bm25)
    hybrid.index_chunks([_chunk("initial", "initial")])

    original_index = semantic.index_chunks

    def fail_index(chunks: list[TextChunk]) -> None:
        original_index(chunks)
        raise RuntimeError("simulated dense failure")

    monkeypatch.setattr(semantic, "index_chunks", fail_index)

    with pytest.raises(RuntimeError, match="simulated dense failure"):
        hybrid.index_chunks([_chunk("new", "new")])

    assert len(semantic.store) == 1
    assert len(bm25) == 2
    assert semantic.store._chunks[0].chunk_id == "initial"
    assert bm25._chunks[0].chunk_id == "existing"
    assert bm25._chunks[1].chunk_id == "initial"
