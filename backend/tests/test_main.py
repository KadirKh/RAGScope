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
