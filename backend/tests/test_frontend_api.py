from __future__ import annotations

import io

import pymupdf
from app.generation.rag_pipeline import RAGPipeline
from app.main import app
from app.retrieval.hybrid_search import HybridSearchResult


def _pdf_bytes() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "RAGScope test document")
    content = document.tobytes()
    document.close()
    return content


def test_document_upload_rejects_non_pdf(authenticated_client) -> None:
    response = authenticated_client.post(
        "/documents/upload",
        files={"file": ("notes.txt", io.BytesIO(b"not a pdf"), "text/plain")},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Only PDF uploads are supported"


def test_document_upload_rejects_pdf_extension_without_signature(tmp_path, monkeypatch, authenticated_client) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", tmp_path)
    previous_status = app.state.document_status
    app.state.document_status = {}
    try:
        response = authenticated_client.post(
            "/documents/upload",
            files={"file": ("notes.pdf", io.BytesIO(b"not a pdf"), "application/pdf")},
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "Uploaded file is not a valid PDF"
        assert list(tmp_path.iterdir()) == []
        assert app.state.document_status == {}
    finally:
        app.state.document_status = previous_status


def test_document_upload_rejects_malformed_pdf_and_cleans_up(tmp_path, monkeypatch, authenticated_client) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", tmp_path)
    previous_status = app.state.document_status
    app.state.document_status = {}
    try:
        response = authenticated_client.post(
            "/documents/upload",
            files={"file": ("corrupt.pdf", io.BytesIO(b"%PDF-1.7\ninvalid"), "application/pdf")},
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "Document processing failed"
        assert list(tmp_path.iterdir()) == []
        assert app.state.document_status == {}
    finally:
        app.state.document_status = previous_status


def test_evaluation_metrics_reports_unavailable_without_saved_file(authenticated_client) -> None:
    response = authenticated_client.get("/evaluation/metrics")

    assert response.status_code == 200
    assert response.json()["available"] is False


class _IndexedRetriever:
    def __init__(self) -> None:
        self.indexed_chunks = []

    def index_chunks(self, chunks) -> None:
        self.indexed_chunks.extend(chunks)

    def search(self, question: str, top_k: int):
        return [
            HybridSearchResult(
                document_id=self.indexed_chunks[0].document_id,
                filename=self.indexed_chunks[0].filename,
                page_number=self.indexed_chunks[0].page_number,
                chunk_id=self.indexed_chunks[0].chunk_id,
                text=self.indexed_chunks[0].text,
                score=1.0,
                semantic_rank=1,
                bm25_rank=1,
                semantic_score=1.0,
                bm25_score=1.0,
            )
        ][:top_k]


def test_document_upload_status_and_qa_share_indexed_document(tmp_path, monkeypatch, authenticated_client) -> None:
    import app.main as main_module

    retriever = _IndexedRetriever()
    previous_pipeline = app.state.rag_pipeline
    previous_status = app.state.document_status
    app.state.rag_pipeline = RAGPipeline(
        retriever=retriever,
        llm_client=type(
            "Generator",
            (),
            {"generate": lambda self, prompt: "The document contains the requested text. [S1]"},
        )(),
    )
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", tmp_path)
    monkeypatch.setattr(main_module, "DATA_DIR", tmp_path)
    app.state.document_status = {}
    try:
        client = authenticated_client
        upload = client.post(
            "/documents/upload",
            files={"file": ("guide.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
        )
        assert upload.status_code == 200
        payload = upload.json()
        assert payload["status"] == "processed"
        assert payload["page_count"] == 1
        assert payload["chunk_count"] == 1
        assert len(retriever.indexed_chunks) == 1

        status = client.get(f"/documents/{payload['document_id']}/status")
        assert status.status_code == 200
        assert status.json()["status"] == "processed"

        answer = client.post("/qa", json={"question": "What is in the guide?"})
        assert answer.status_code == 200
        assert answer.json()["citations"] == ["S1"]
        assert answer.json()["sources"][0]["filename"] == "guide.pdf"
    finally:
        app.state.rag_pipeline = previous_pipeline
        app.state.document_status = previous_status


def test_upload_limit_and_failed_processing_remove_saved_file(tmp_path, monkeypatch, authenticated_client) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", tmp_path)
    monkeypatch.setattr(main_module, "MAX_UPLOAD_BYTES", 10)
    response = authenticated_client.post(
        "/documents/upload",
        files={"file": ("large.pdf", io.BytesIO(b"01234567890"), "application/pdf")},
    )

    assert response.status_code == 413
    assert list(tmp_path.iterdir()) == []


def test_evaluation_metrics_reads_valid_and_rejects_malformed_files(tmp_path, monkeypatch, authenticated_client) -> None:
    import app.main as main_module

    metrics_path = tmp_path / "metrics.json"
    monkeypatch.setattr(main_module, "EVALUATION_METRICS_PATH", metrics_path)
    metrics_path.write_text('{"metrics": {"recall": 0.8}}', encoding="utf-8")
    valid = authenticated_client.get("/evaluation/metrics")
    assert valid.status_code == 200
    assert valid.json()["metrics"] == {"recall": 0.8}

    metrics_path.write_text('{"metrics": {"recall": "unknown"}}', encoding="utf-8")
    malformed = authenticated_client.get("/evaluation/metrics")
    assert malformed.status_code == 500
