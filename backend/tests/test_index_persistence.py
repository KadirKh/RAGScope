from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest
from app.ingestion.chunker import TextChunk
from app.persistence import DocumentRepository
from app.retrieval.bm25_retriever import BM25Retriever
from app.retrieval.hybrid_search import HybridSearch
from app.retrieval.index_persistence import IndexGenerationStore, IndexPersistenceError
from app.retrieval.search import SemanticSearch


class FakeEncoder:
    dimension = 3
    model_name = "test-encoder-v1"
    calls: ClassVar[int] = 0

    def encode(self, texts: list[str]) -> np.ndarray:
        type(self).calls += 1
        return np.asarray(
            [[1.0, 0.0, 0.0] if text == "alpha" else [0.0, 1.0, 0.0] for text in texts],
            dtype=np.float32,
        )


def _chunks() -> list[TextChunk]:
    return [
        TextChunk("doc", "notes.pdf", 1, "doc-p1-c0", "alpha"),
        TextChunk("doc", "notes.pdf", 2, "doc-p2-c0", "beta"),
    ]


def _hybrid() -> HybridSearch:
    return HybridSearch(
        semantic_search=SemanticSearch(encoder=FakeEncoder()),
        bm25_retriever=BM25Retriever(),
    )


def _store(tmp_path: Path) -> tuple[IndexGenerationStore, DocumentRepository]:
    repository = DocumentRepository(tmp_path / "ragscope.sqlite3")
    repository.initialize()
    return IndexGenerationStore(tmp_path, repository), repository


def test_faiss_round_trip_restores_dense_and_bm25(tmp_path: Path) -> None:
    store, repository = _store(tmp_path)
    chunks = _chunks()
    original = _hybrid()
    original.index_chunks(chunks)
    store.save_generation(original, chunks)

    restored = _hybrid()
    FakeEncoder.calls = 0
    store.restore_or_rebuild(restored, list(reversed(chunks)))

    assert FakeEncoder.calls == 0
    assert [result.chunk_id for result in restored.search("alpha", 2)] == [
        "doc-p1-c0",
        "doc-p2-c0",
    ]
    assert repository.active_index_manifest() is not None


def test_missing_index_rebuilds_from_chunks(tmp_path: Path) -> None:
    store, repository = _store(tmp_path)
    chunks = _chunks()
    hybrid = _hybrid()
    hybrid.index_chunks(chunks)
    store.save_generation(hybrid, chunks)
    manifest = repository.active_index_manifest()
    assert manifest is not None
    (tmp_path / manifest.directory / "faiss.index").unlink()

    restored = _hybrid()
    FakeEncoder.calls = 0
    store.restore_or_rebuild(restored, chunks)

    assert FakeEncoder.calls > 0
    assert restored.search("alpha", 1)[0].chunk_id == "doc-p1-c0"
    assert (tmp_path / manifest.directory / "faiss.index").exists() is False
    assert repository.active_index_manifest().generation_id != manifest.generation_id


def test_corrupt_manifest_rebuilds_safely(tmp_path: Path) -> None:
    store, repository = _store(tmp_path)
    chunks = _chunks()
    hybrid = _hybrid()
    hybrid.index_chunks(chunks)
    store.save_generation(hybrid, chunks)
    manifest = repository.active_index_manifest()
    assert manifest is not None
    path = tmp_path / manifest.directory / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["chunk_ids"] = list(reversed(data["chunk_ids"]))
    path.write_text(json.dumps(data), encoding="utf-8")

    restored = _hybrid()
    store.restore_or_rebuild(restored, chunks)

    assert restored.search("alpha", 1)[0].chunk_id == "doc-p1-c0"
    assert repository.active_index_manifest().generation_id != manifest.generation_id


@pytest.mark.parametrize(
    ("field", "value"),
    [("embedding_model", "other-model"), ("embedding_dimension", 99)],
)
def test_manifest_configuration_mismatch_rebuilds(
    tmp_path: Path, field: str, value: object
) -> None:
    store, repository = _store(tmp_path)
    chunks = _chunks()
    hybrid = _hybrid()
    hybrid.index_chunks(chunks)
    store.save_generation(hybrid, chunks)
    manifest = repository.active_index_manifest()
    assert manifest is not None
    path = tmp_path / manifest.directory / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data[field] = value
    path.write_text(json.dumps(data), encoding="utf-8")

    restored = _hybrid()
    store.restore_or_rebuild(restored, chunks)

    results = restored.search("beta", 2)
    assert any(
        result.chunk_id == "doc-p2-c0" and result.semantic_rank == 1
        for result in results
    )
    assert {result.chunk_id for result in results} == {"doc-p1-c0", "doc-p2-c0"}
    assert repository.active_index_manifest().generation_id != manifest.generation_id


def test_failed_generation_save_keeps_previous_active_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, repository = _store(tmp_path)
    chunks = _chunks()
    hybrid = _hybrid()
    hybrid.index_chunks(chunks)
    store.save_generation(hybrid, chunks)
    previous = repository.active_index_manifest()
    assert previous is not None

    def fail_write(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("app.retrieval.index_persistence.faiss.write_index", fail_write)
    with pytest.raises(IndexPersistenceError):
        store.save_generation(hybrid, chunks)

    active = repository.active_index_manifest()
    assert active is not None
    assert active.generation_id == previous.generation_id
    assert not list((tmp_path / "indexes" / "generations").glob(".staging-*"))


def test_new_chunks_update_both_retrievers_and_active_generation(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    initial = _chunks()
    hybrid = _hybrid()
    hybrid.index_chunks(initial)
    store.save_generation(hybrid, initial)

    added = TextChunk("doc", "notes.pdf", 3, "doc-p3-c0", "alpha")
    hybrid.index_chunks([added])
    all_chunks = [*initial, added]
    store.save_generation(hybrid, all_chunks)

    restored = _hybrid()
    store.restore_or_rebuild(restored, all_chunks)

    assert len(restored.semantic_search.store) == 3
    assert len(restored.bm25_retriever) == 3
    assert any(result.chunk_id == "doc-p3-c0" for result in restored.search("alpha", 3))


def test_empty_database_restores_empty_retrievers(tmp_path: Path) -> None:
    store, _ = _store(tmp_path)
    hybrid = _hybrid()

    store.restore_or_rebuild(hybrid, [])

    assert len(hybrid.semantic_search.store) == 0
    assert len(hybrid.bm25_retriever) == 0
