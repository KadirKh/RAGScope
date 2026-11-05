import re

from app.main import app
from app.persistence import DocumentRepository
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "RAGScope"}


def test_root_returns_project_description() -> None:
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "RAGScope"
    assert "question-answering" in payload["description"]
    assert "retrieval" in payload["description"]
    assert "hallucination" in payload["description"]


def test_cors_allows_configured_development_origin() -> None:
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unconfigured_origin() -> None:
    response = client.get("/health", headers={"Origin": "https://untrusted.example"})

    assert "access-control-allow-origin" not in response.headers


def test_health_is_lightweight(monkeypatch) -> None:
    import app.main as main_module

    monkeypatch.setattr(
        main_module,
        "_rebuild_indexes_locked",
        lambda _: (_ for _ in ()).throw(AssertionError("health rebuilt indexes")),
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "RAGScope"}


def test_ready_reports_database_and_generation_configuration(tmp_path, monkeypatch) -> None:
    previous_repository = app.state.persistence
    previous_startup = app.state.startup_complete
    previous_database = app.state.database_ready
    try:
        app.state.persistence = DocumentRepository(tmp_path / "ready.sqlite3")
        app.state.startup_complete = True
        app.state.database_ready = True
        response = client.get("/ready")
    finally:
        app.state.persistence = previous_repository
        app.state.startup_complete = previous_startup
        app.state.database_ready = previous_database

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["database_ready"] is True
    assert "google_api_key" not in payload
    assert "prompt" not in payload


def test_ready_returns_503_when_database_is_unavailable(monkeypatch) -> None:
    import app.main as main_module

    monkeypatch.setattr(
        main_module.app.state.persistence,
        "initialize",
        lambda: (_ for _ in ()).throw(OSError("database unavailable")),
    )
    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "database unavailable" not in response.text


def test_qa_emits_correlated_safe_timing_log(caplog, authenticated_client) -> None:
    from app.generation.rag_pipeline import RAGPipeline

    previous = app.state.rag_pipeline
    app.state.rag_pipeline = RAGPipeline(
        _TimingRetriever(),
        _TimingGenerator(),
    )
    app.state.user_retrievers[app.state.test_user_id] = _TimingRetriever()
    try:
        with caplog.at_level("INFO", logger="app.main"):
            response = authenticated_client.post("/qa", json={"question": "safe question"})
    finally:
        app.state.rag_pipeline = previous

    assert response.status_code == 200
    timing = next(record.message for record in caplog.records if "QA_TIMING request_id=" in record.message and "total_ms=" in record.message)
    request_id = re.search(r"request_id=([0-9a-f]+)", timing)
    assert request_id is not None
    assert "embedding_ms=" in timing
    assert "generation_ms=" in timing
    assert "safe question" not in timing
    assert "secret" not in timing


class _TimingRetriever:
    def search(self, question: str, top_k: int):
        from app.retrieval.hybrid_search import HybridSearchResult

        return [
            HybridSearchResult(
                document_id="doc",
                filename="safe.pdf",
                page_number=1,
                chunk_id="doc-p1-c0",
                text="safe evidence",
                score=1.0,
                semantic_rank=1,
                bm25_rank=1,
                semantic_score=1.0,
                bm25_score=1.0,
            )
        ]


class _TimingGenerator:
    def generate(self, prompt: str) -> str:
        return "Grounded answer [S1]"
