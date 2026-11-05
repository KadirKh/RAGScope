from __future__ import annotations

import io
from pathlib import Path
from typing import ClassVar

import numpy as np
import pymupdf
import pytest
from app.generation.rag_pipeline import RAGPipeline
from app.main import app
from app.persistence import DocumentRepository
from app.retrieval.bm25_retriever import BM25Retriever
from app.retrieval.hybrid_search import HybridSearch
from app.retrieval.search import SemanticSearch
from fastapi.testclient import TestClient


class FakeEncoder:
    dimension = 3
    model_name = "management-test-encoder"
    vectors: ClassVar[dict[str, list[float]]] = {
        "alpha": [1.0, 0.0, 0.0],
        "beta": [0.0, 1.0, 0.0],
    }

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(
            [self.vectors.get(text, [0.0, 0.0, 1.0]) for text in texts],
            dtype=np.float32,
        )


def _pdf_bytes(text: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def _pipeline() -> RAGPipeline:
    return RAGPipeline(
        retriever=HybridSearch(
            semantic_search=SemanticSearch(encoder=FakeEncoder()),
            bm25_retriever=BM25Retriever(),
        ),
        llm_client=type(
            "Generator",
            (),
            {"generate": lambda self, prompt: "Grounded answer [S1]"},
        )(),
    )


@pytest.fixture
def management_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import app.main as main_module

    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    previous_status = app.state.document_status
    previous_ready = app.state.retrieval_ready
    previous_error = app.state.retrieval_error
    previous_user_retrievers = app.state.user_retrievers
    data_dir = tmp_path / "data"
    app.state.persistence = DocumentRepository(data_dir / "ragscope.sqlite3")
    app.state.rag_pipeline = _pipeline()
    app.state.document_status = {}
    app.state.retrieval_ready = True
    app.state.retrieval_error = None
    app.state.user_retrievers = {}
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", data_dir / "documents")
    try:
        with TestClient(app) as client:
            user = app.state.persistence.create_user(
                "00000000-0000-4000-8000-000000000002",
                "management@example.com",
                "unused-test-hash",
            )
            from app.core.auth import create_access_token
            client.headers.update(
                {"Authorization": f"Bearer {create_access_token(user.user_id)}"}
            )
            yield client, data_dir, app.state.persistence
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline
        app.state.document_status = previous_status
        app.state.retrieval_ready = previous_ready
        app.state.retrieval_error = previous_error
        app.state.user_retrievers = previous_user_retrievers


def _upload(client: TestClient, filename: str, text: str) -> dict:
    response = client.post(
        "/documents/upload",
        files={"file": (filename, io.BytesIO(_pdf_bytes(text)), "application/pdf")},
    )
    assert response.status_code == 200, response.json()
    return response.json()


def test_document_listing_details_and_index_status(management_app) -> None:
    client, _, _ = management_app
    first = _upload(client, "first.pdf", "alpha")
    second = _upload(client, "second.pdf", "beta")

    listed = client.get("/documents")
    assert listed.status_code == 200
    assert [item["document_id"] for item in listed.json()] == [
        second["document_id"],
        first["document_id"],
    ]
    assert listed.json()[0]["filename"] == "second.pdf"
    assert "stored_path" not in listed.json()[0]

    details = client.get(f"/documents/{first['document_id']}")
    assert details.status_code == 200
    assert details.json()["filename"] == "first.pdf"
    assert "chunks" not in details.json()
    assert client.get("/documents/unknown-id").status_code == 404

    status = client.get("/indexes/status")
    assert status.status_code == 200
    assert status.json()["ready"] is True
    assert status.json()["persisted_chunk_count"] == status.json()["indexed_chunk_count"]
    assert status.json()["active_generation_id"]


def test_rebuild_and_delete_remove_document_from_all_retrievers(management_app) -> None:
    client, data_dir, repository = management_app
    first = _upload(client, "first.pdf", "alpha")
    second = _upload(client, "second.pdf", "beta")
    first_path = data_dir / repository.get(first["document_id"]).stored_path

    rebuilt = client.post("/indexes/rebuild")
    assert rebuilt.status_code == 200
    assert rebuilt.json()["status"] == "ready"

    deleted = client.delete(f"/documents/{first['document_id']}")
    assert deleted.status_code == 200
    assert deleted.json()["status"] == "deleted"
    assert not first_path.exists()
    assert repository.get(first["document_id"]) is None
    assert all(
        result.document_id != first["document_id"]
        for result in app.state.rag_pipeline.retriever.search("alpha", top_k=10)
    )
    assert app.state.rag_pipeline.retriever.search("beta", top_k=1)[0].document_id == second[
        "document_id"
    ]
    assert client.delete(f"/documents/{first['document_id']}").status_code == 404


def test_delete_missing_pdf_is_safe_and_rebuilds_indexes(management_app) -> None:
    client, data_dir, repository = management_app
    uploaded = _upload(client, "missing.pdf", "alpha")
    document = repository.get(uploaded["document_id"])
    assert document is not None
    (data_dir / document.stored_path).unlink()

    response = client.delete(f"/documents/{uploaded['document_id']}")

    assert response.status_code == 200, response.json()
    assert repository.get(uploaded["document_id"]) is None
    assert client.get("/indexes/status").json()["ready"] is True


def test_empty_rebuild_starts_cleanly(management_app) -> None:
    client, _, _ = management_app

    response = client.post("/indexes/rebuild")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["indexed_chunk_count"] == 0
    status = client.get("/indexes/status").json()
    assert status["ready"] is True
    assert status["persisted_chunk_count"] == 0
    assert status["indexed_chunk_count"] == 0


def test_index_status_rejects_missing_active_faiss_generation(management_app) -> None:
    client, data_dir, repository = management_app
    _upload(client, "missing-index.pdf", "alpha")
    manifest = repository.active_index_manifest()
    assert manifest is not None
    (data_dir / manifest.directory / "faiss.index").unlink()

    status = client.get("/indexes/status")

    assert status.status_code == 200
    assert status.json()["ready"] is False
    assert status.json()["dense_status"] == "unavailable"


def test_index_status_rejects_corrupt_active_manifest(management_app) -> None:
    client, data_dir, repository = management_app
    _upload(client, "corrupt-manifest.pdf", "alpha")
    manifest = repository.active_index_manifest()
    assert manifest is not None
    (data_dir / manifest.directory / "manifest.json").write_text("{", encoding="utf-8")

    status = client.get("/indexes/status")

    assert status.status_code == 200
    assert status.json()["ready"] is False


def test_index_status_rejects_dense_bm25_chunk_mismatch(management_app) -> None:
    client, _, _ = management_app
    _upload(client, "mismatch.pdf", "alpha")
    app.state.rag_pipeline.retriever.bm25_retriever._replace_chunks([])

    status = client.get("/indexes/status")

    assert status.status_code == 200
    assert status.json()["ready"] is False


def test_index_status_reports_recovery_in_progress(management_app) -> None:
    client, _, _ = management_app
    previous = app.state.index_operation_in_progress
    app.state.index_operation_in_progress = True
    try:
        status = client.get("/indexes/status")
    finally:
        app.state.index_operation_in_progress = previous

    assert status.status_code == 200
    assert status.json()["operation_in_progress"] is True
    assert status.json()["dense_status"] == "rebuilding"


def test_failed_delete_marks_retrieval_unavailable_without_stale_success(
    management_app, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, repository = management_app
    uploaded = _upload(client, "failed-delete.pdf", "alpha")

    import app.main as main_module

    def fail_rebuild(_: DocumentRepository) -> None:
        raise RuntimeError("simulated rebuild failure")

    monkeypatch.setattr(main_module, "_rebuild_indexes_locked", fail_rebuild)
    response = client.delete(f"/documents/{uploaded['document_id']}")

    assert response.status_code == 503, response.json()
    assert repository.get(uploaded["document_id"]) is None
    assert client.get("/indexes/status").json()["ready"] is False
    qa = client.post("/qa", json={"question": "alpha"})
    assert qa.status_code == 503
