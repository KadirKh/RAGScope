from __future__ import annotations

from typing import ClassVar

import numpy as np
import pytest
from app.ingestion.chunker import TextChunk
from app.retrieval.embeddings import (
    DEFAULT_EMBEDDING_DIMENSION,
    SentenceTransformerEncoder,
    l2_normalize,
    validate_texts,
)
from app.retrieval.search import SemanticSearch
from app.retrieval.vector_store import FaissVectorStore


class FakeEncoder:
    """Deterministic unit vectors so FAISS tests never download a model."""

    dimension = 4

    _vectors: ClassVar[dict[str, np.ndarray]] = {
        "the cat sat on the mat": np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        "felines enjoy sitting indoors": np.array([0.9, 0.1, 0.0, 0.0], dtype=np.float32),
        "airplanes fly at high altitude": np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32),
        "cats on a mat": np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
    }

    def encode(self, texts: list[str]) -> np.ndarray:
        validated = validate_texts(texts)
        if not validated:
            return np.zeros((0, self.dimension), dtype=np.float32)
        rows = []
        for text in validated:
            if text in self._vectors:
                rows.append(self._vectors[text])
            else:
                seeded = np.zeros(self.dimension, dtype=np.float32)
                seeded[abs(hash(text)) % self.dimension] = 1.0
                rows.append(seeded)
        return l2_normalize(np.vstack(rows))


def _chunk(chunk_id: str, text: str, page: int = 1) -> TextChunk:
    return TextChunk(
        document_id="doc-1",
        filename="notes.pdf",
        page_number=page,
        chunk_id=chunk_id,
        text=text,
    )


def test_l2_normalize_returns_finite_unit_float32_rows() -> None:
    matrix = np.array([[3.0, 4.0], [0.0, 2.0]], dtype=np.float64)
    normalized = l2_normalize(matrix)

    assert normalized.dtype == np.float32
    assert normalized.shape == (2, 2)
    assert np.isfinite(normalized).all()
    norms = np.linalg.norm(normalized, axis=1)
    np.testing.assert_allclose(norms, 1.0, rtol=1e-5)


def test_encode_empty_list_returns_2d_float32() -> None:
    encoder = FakeEncoder()
    embeddings = encoder.encode([])

    assert embeddings.shape == (0, encoder.dimension)
    assert embeddings.dtype == np.float32


def test_encode_rejects_invalid_input() -> None:
    encoder = FakeEncoder()
    with pytest.raises(ValueError, match="list of strings"):
        encoder.encode("not a list")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="must be a string"):
        encoder.encode([1, 2])  # type: ignore[list-item]


def test_vector_store_preserves_metadata_and_order() -> None:
    encoder = FakeEncoder()
    chunks = [
        _chunk("doc-1-p1-c0", "the cat sat on the mat", page=1),
        _chunk("doc-1-p2-c0", "airplanes fly at high altitude", page=2),
        _chunk("doc-1-p3-c0", "felines enjoy sitting indoors", page=3),
    ]
    store = FaissVectorStore(encoder.dimension)
    store.add(encoder.encode([chunk.text for chunk in chunks]), chunks)

    results = store.search(encoder.encode(["cats on a mat"]), top_k=3)

    assert [result.chunk_id for result in results] == [
        "doc-1-p1-c0",
        "doc-1-p3-c0",
        "doc-1-p2-c0",
    ]
    assert results[0].document_id == "doc-1"
    assert results[0].filename == "notes.pdf"
    assert results[0].page_number == 1
    assert results[0].text == "the cat sat on the mat"
    assert results[0].score >= results[1].score >= results[2].score


def test_semantic_search_indexes_chunks_and_limits_top_k() -> None:
    search = SemanticSearch(encoder=FakeEncoder())
    search.index_chunks(
        [
            _chunk("a", "the cat sat on the mat"),
            _chunk("b", "airplanes fly at high altitude"),
            _chunk("c", "felines enjoy sitting indoors"),
        ]
    )

    results = search.search("cats on a mat", top_k=2)

    assert len(results) == 2
    assert results[0].chunk_id == "a"
    assert results[1].chunk_id == "c"


def test_empty_index_returns_no_results() -> None:
    store = FaissVectorStore(4)
    query = l2_normalize(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32))
    assert store.search(query, top_k=5) == []


def test_search_rejects_invalid_top_k_and_dimension() -> None:
    store = FaissVectorStore(4)
    store.add(
        l2_normalize(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)),
        [_chunk("only", "the cat sat on the mat")],
    )
    query = l2_normalize(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32))

    with pytest.raises(ValueError, match="top_k"):
        store.search(query, top_k=0)
    with pytest.raises(ValueError, match="dimension"):
        store.search(np.array([[1.0, 0.0]], dtype=np.float32), top_k=1)


def test_add_rejects_mismatched_shapes() -> None:
    store = FaissVectorStore(4)
    with pytest.raises(ValueError, match="dimension"):
        store.add(
            np.ones((1, 3), dtype=np.float32),
            [_chunk("x", "hello")],
        )
    with pytest.raises(ValueError, match="embeddings and"):
        store.add(
            np.ones((2, 4), dtype=np.float32),
            [_chunk("x", "hello")],
        )


def test_semantic_search_rejects_blank_query() -> None:
    search = SemanticSearch(encoder=FakeEncoder())
    search.index_chunks([_chunk("a", "the cat sat on the mat")])
    with pytest.raises(ValueError, match="non-empty"):
        search.search("   ")


@pytest.mark.integration
def test_minilm_encodes_finite_384d_vectors_and_ranks_related_text() -> None:
    encoder = SentenceTransformerEncoder()
    texts = [
        "The patient was prescribed ibuprofen for inflammation.",
        "Jet engines produce thrust by accelerating exhaust gases.",
    ]
    embeddings = encoder.encode(texts)

    assert embeddings.shape == (2, DEFAULT_EMBEDDING_DIMENSION)
    assert embeddings.dtype == np.float32
    assert np.isfinite(embeddings).all()
    np.testing.assert_allclose(np.linalg.norm(embeddings, axis=1), 1.0, rtol=1e-4)

    search = SemanticSearch(encoder=encoder)
    search.index_chunks(
        [
            _chunk("medical", texts[0]),
            _chunk("aviation", texts[1]),
        ]
    )
    results = search.search("Which medicine treats inflammation?", top_k=2)

    assert results[0].chunk_id == "medical"
    assert results[0].score > results[1].score
