from __future__ import annotations

import hashlib
import io
import sqlite3
from pathlib import Path
from typing import ClassVar

import numpy as np
import pymupdf
import pytest
from app.generation.rag_pipeline import RAGPipeline
from app.ingestion.chunker import TextChunk
from app.main import app
from app.persistence import DocumentRepository
from app.persistence.database import SCHEMA_VERSION, connect
from app.retrieval.bm25_retriever import BM25Retriever
from app.retrieval.hybrid_search import HybridSearch
from app.retrieval.search import SemanticSearch
from fastapi.testclient import TestClient


def _pdf_bytes(text: str = "Persistent RAGScope content") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def _chunk(chunk_id: str, text: str) -> TextChunk:
    return TextChunk("doc-1", "notes.pdf", 1, chunk_id, text)


class FakeEncoder:
    dimension = 3
    vectors: ClassVar[dict[str, list[float]]] = {
        "Persistent RAGScope content": [1.0, 0.0, 0.0],
        "persistent": [1.0, 0.0, 0.0],
    }

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(
            [self.vectors.get(text, [0.0, 1.0, 0.0]) for text in texts],
            dtype=np.float32,
        )


def test_schema_is_idempotent_and_versioned(tmp_path: Path) -> None:
    repository = DocumentRepository(tmp_path / "ragscope.sqlite3")

    repository.initialize()
    repository.initialize()

    with sqlite3.connect(repository.database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        version = connection.execute(
            "SELECT value FROM app_metadata WHERE key = 'schema_version'"
        ).fetchone()[0]

    assert {"documents", "chunks", "index_manifests", "app_metadata"} <= tables
    assert version == str(SCHEMA_VERSION)


def test_repository_persists_document_and_chunks_with_constraints(tmp_path: Path) -> None:
    repository = DocumentRepository(tmp_path / "ragscope.sqlite3")
    repository.initialize()
    repository.create_processing(
        document_id="doc-1",
        filename="notes.pdf",
        stored_path="documents/doc-1.pdf",
        size_bytes=3,
        sha256="abc",
    )
    chunks = [_chunk("doc-1-p1-c0", "hello")]
    repository.store_chunks("doc-1", chunks, page_count=1)
    repository.mark_processed("doc-1")

    document = repository.get("doc-1")
    assert document is not None
    assert document.status == "processed"
    assert document.page_count == 1
    assert document.chunk_count == 1
    assert repository.chunks_for_document("doc-1") == chunks

    with pytest.raises(sqlite3.IntegrityError):
        repository.store_chunks("doc-1", [chunks[0], chunks[0]])
    assert repository.chunks_for_document("doc-1") == chunks

    with pytest.raises(sqlite3.IntegrityError), connect(repository.database_path) as connection:
        connection.execute(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("orphan", "missing", "notes.pdf", 1, 0, "x", "now"),
        )


def test_upload_persists_file_metadata_and_restart_recovery(
    tmp_path: Path, monkeypatch, authenticated_client
) -> None:
    import app.main as main_module

    data_dir = tmp_path / "data"
    documents_dir = data_dir / "documents"
    repository = DocumentRepository(data_dir / "ragscope.sqlite3")
    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    app.state.persistence = repository
    repository.create_user(
        "00000000-0000-4000-8000-000000000001", "test@example.com", "unused-test-hash"
    )
    app.state.rag_pipeline = RAGPipeline(
        retriever=HybridSearch(
            semantic_search=SemanticSearch(encoder=FakeEncoder()),
            bm25_retriever=BM25Retriever(),
        ),
        llm_client=type(
            "Generator",
            (),
            {"generate": lambda self, prompt: "Persistent content [S1]"},
        )(),
    )
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", documents_dir)
    app.state.document_status = {}
    try:
        content = _pdf_bytes()
        response = authenticated_client.post(
            "/documents/upload",
            files={"file": ("guide.pdf", io.BytesIO(content), "application/pdf")},
        )
        assert response.status_code == 200
        payload = response.json()
        document = repository.get(payload["document_id"])
        assert document is not None
        assert document.filename == "guide.pdf"
        assert document.size_bytes == len(content)
        assert document.sha256 == hashlib.sha256(content).hexdigest()
        assert repository.chunks_for_document(document.document_id)
        assert (data_dir / document.stored_path).exists()
        assert repository.active_index_manifest() is not None

        app.state.rag_pipeline = RAGPipeline(
            retriever=HybridSearch(
                semantic_search=SemanticSearch(encoder=FakeEncoder()),
                bm25_retriever=BM25Retriever(),
            ),
            llm_client=type(
                "Generator",
                (),
                {"generate": lambda self, prompt: "Persistent content [S1]"},
            )(),
        )
        with TestClient(app, headers=authenticated_client.headers) as restarted_client:
            status = restarted_client.get(f"/documents/{document.document_id}/status")
            assert status.status_code == 200
            assert status.json()["status"] == "processed"
            results = app.state.rag_pipeline.retriever.search("persistent", top_k=1)
            assert results[0].filename == "guide.pdf"
            assert results[0].document_id == document.document_id
            assert results[0].page_number == 1
            answer = restarted_client.post(
                "/qa", json={"question": "What is persistent?", "top_k": 1}
            )
            assert answer.status_code == 200
            assert answer.json()["citations"] == ["S1"]
            assert answer.json()["sources"][0]["document_id"] == document.document_id

            second = restarted_client.post(
                "/documents/upload",
                files={
                    "file": (
                        "second.pdf",
                        io.BytesIO(_pdf_bytes("Second document keyword")),
                        "application/pdf",
                    )
                },
            )
            assert second.status_code == 200
            second_id = second.json()["document_id"]
            second_chunks = repository.chunks_for_document(second_id)
            assert second_chunks
            assert len(app.state.rag_pipeline.retriever.semantic_search.store) == (
                len(repository.all_active_chunks())
            )
            assert len(app.state.rag_pipeline.retriever.bm25_retriever) == (
                len(repository.all_active_chunks())
            )
            second_results = app.state.rag_pipeline.retriever.search("keyword", top_k=2)
            assert any(result.document_id == second_id for result in second_results)
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline


def test_missing_pdf_marks_document_failed_without_indexing(tmp_path: Path) -> None:
    repository = DocumentRepository(tmp_path / "ragscope.sqlite3")
    repository.initialize()
    repository.create_processing(
        document_id="missing",
        filename="missing.pdf",
        stored_path="documents/missing.pdf",
        size_bytes=1,
        sha256="missing",
    )

    assert repository.get("missing").status == "processing"  # type: ignore[union-attr]
    repository.mark_failed("missing", "Stored PDF is missing")
    failed = repository.get("missing")
    assert failed is not None
    assert failed.status == "failed"
    assert repository.chunks_for_document("missing") == []


def test_failed_indexing_cleans_chunks_and_staged_files(
    tmp_path: Path, monkeypatch, authenticated_client
) -> None:
    import app.main as main_module

    class FailingRetriever:
        def index_chunks(self, chunks: list[TextChunk]) -> None:
            raise RuntimeError("indexing failed")

    data_dir = tmp_path / "data"
    repository = DocumentRepository(data_dir / "ragscope.sqlite3")
    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    app.state.persistence = repository
    repository.create_user(
        "00000000-0000-4000-8000-000000000001", "test@example.com", "unused-test-hash"
    )
    app.state.rag_pipeline = RAGPipeline(
        retriever=FailingRetriever(),
        llm_client=type("Generator", (), {"generate": lambda self, prompt: ""})(),
    )
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", data_dir / "documents")
    try:
        response = authenticated_client.post(
            "/documents/upload",
            files={"file": ("failed.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
        )

        assert response.status_code == 422
        document = repository.list_all()[0]
        assert document.status == "failed"
        assert repository.chunks_for_document(document.document_id) == []
        assert list((data_dir / "documents").glob("*.pdf")) == []
        assert not (data_dir / "documents" / ".staging").exists()
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline


def test_failed_generation_save_rolls_back_document_and_retrieval_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, authenticated_client
) -> None:
    import app.main as main_module

    data_dir = tmp_path / "data"
    documents_dir = data_dir / "documents"
    repository = DocumentRepository(data_dir / "ragscope.sqlite3")
    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    app.state.persistence = repository
    repository.create_user(
        "00000000-0000-4000-8000-000000000001", "test@example.com", "unused-test-hash"
    )
    app.state.rag_pipeline = RAGPipeline(
        retriever=HybridSearch(
            semantic_search=SemanticSearch(encoder=FakeEncoder()),
            bm25_retriever=BM25Retriever(),
        ),
        llm_client=type("Generator", (), {"generate": lambda self, prompt: ""})(),
    )
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", documents_dir)

    def fail_save(*_: object, **__: object) -> None:
        raise RuntimeError("simulated generation save failure")

    monkeypatch.setattr(main_module.IndexGenerationStore, "save_generation", fail_save)
    try:
        response = authenticated_client.post(
            "/documents/upload",
            files={"file": ("failed-generation.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
        )

        assert response.status_code == 422
        document = repository.list_all()[0]
        assert document.status == "failed"
        assert repository.chunks_for_document(document.document_id) == []
        assert len(app.state.rag_pipeline.retriever.semantic_search.store) == 0
        assert len(app.state.rag_pipeline.retriever.bm25_retriever) == 0
        assert repository.active_index_manifest() is None
        assert list(documents_dir.glob("*.pdf")) == []
        assert not list((data_dir / "indexes" / "generations").glob(".staging-*"))
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline
