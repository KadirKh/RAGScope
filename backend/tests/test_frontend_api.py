from __future__ import annotations

import io

import pymupdf
from app.main import app
from fastapi.testclient import TestClient


def _pdf_bytes() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "RAGScope test document")
    content = document.tobytes()
    document.close()
    return content


def test_document_upload_rejects_non_pdf() -> None:
    response = TestClient(app).post(
        "/documents/upload",
        files={"file": ("notes.txt", io.BytesIO(b"not a pdf"), "text/plain")},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Only PDF uploads are supported"


def test_evaluation_metrics_reports_unavailable_without_saved_file() -> None:
    response = TestClient(app).get("/evaluation/metrics")

    assert response.status_code == 200
    assert response.json()["available"] is False
