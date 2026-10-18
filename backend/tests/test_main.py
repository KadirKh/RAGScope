from fastapi.testclient import TestClient

from app.main import app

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
