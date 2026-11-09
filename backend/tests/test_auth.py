from __future__ import annotations

import jwt
import numpy as np
from app.generation.rag_pipeline import RAGPipeline
from app.ingestion.chunker import TextChunk
from app.main import app
from app.persistence import DocumentRepository
from app.retrieval.hybrid_search import HybridSearch
from app.retrieval.search import SemanticSearch
from fastapi.testclient import TestClient


class _Encoder:
    dimension = 2

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.array([[1.0, 0.0] if "alpha" in text.lower() else [0.0, 1.0] for text in texts], dtype=np.float32)


class _Generator:
    def generate(self, prompt: str) -> str:
        return "The requested evidence is available. [S1]"


def _token(client: TestClient, email: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": "Strongpass123"})
    return response.json()["access_token"]


def test_authentication_and_document_ownership(tmp_path, monkeypatch) -> None:
    repository = DocumentRepository(tmp_path / "auth.sqlite3")
    monkeypatch.setattr("app.main.DATABASE_PATH", tmp_path / "auth.sqlite3")
    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    previous_retrievers = app.state.user_retrievers
    app.state.persistence = repository
    app.state.rag_pipeline = RAGPipeline(
        HybridSearch(semantic_search=SemanticSearch(encoder=_Encoder())),
        _Generator(),
    )
    app.state.user_retrievers = {}
    try:
        client = TestClient(app)
        first = client.post("/api/auth/register", json={"email": "A@EXAMPLE.COM", "password": "Strongpass123"})
        second = client.post("/api/auth/register", json={"email": "b@example.com", "password": "Strongpass123"})
        assert first.status_code == 201
        assert second.status_code == 201
        assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "Strongpass123"}).status_code == 409
        assert client.get("/documents").status_code == 401

        user_a = first.json()["user_id"]
        user_b = second.json()["user_id"]
        for user_id, text in ((user_a, "alpha private evidence"), (user_b, "beta private evidence")):
            repository.create_processing(
                document_id=f"{user_id}-doc",
                filename=f"{user_id}.pdf",
                stored_path=f"documents/{user_id}.pdf",
                size_bytes=1,
                sha256=user_id,
                owner_id=user_id,
            )
            repository.store_chunks(
                f"{user_id}-doc",
                [TextChunk(f"{user_id}-doc", f"{user_id}.pdf", 1, f"{user_id}-doc-p1-c0", text)],
                page_count=1,
            )
            repository.mark_processed(f"{user_id}-doc")

        token_a = _token(client, "a@example.com")
        token_b = _token(client, "b@example.com")
        response_a = client.post("/qa", headers={"Authorization": f"Bearer {token_a}"}, json={"question": "private"})
        response_b = client.post("/qa", headers={"Authorization": f"Bearer {token_b}"}, json={"question": "private"})
        assert response_a.status_code == 200
        assert response_b.status_code == 200
        assert response_a.json()["sources"][0]["text"] == "alpha private evidence"
        assert response_b.json()["sources"][0]["text"] == "beta private evidence"
        assert client.get("/documents", headers={"Authorization": f"Bearer {token_a}"}).json()[0]["document_id"] == f"{user_a}-doc"
        assert client.get(f"/documents/{user_b}-doc", headers={"Authorization": f"Bearer {token_a}"}).status_code == 404
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer malformed"}).status_code == 401
        assert client.post(
            "/api/auth/register",
            json={"email": "weak@example.com", "password": "short"},
        ).status_code == 422
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline
        app.state.user_retrievers = previous_retrievers


def test_jwt_rejects_expired_tampered_wrong_algorithm_and_missing_subject(
    registered_user, authenticated_client
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.core.config import get_settings

    secret = get_settings().jwt_secret_key or "development-only-secret-key-change-me-0123456789"
    expired = jwt.encode(
        {
            "sub": registered_user["user_id"],
            "iat": datetime.now(UTC) - timedelta(hours=1),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        secret,
        algorithm="HS256",
    )
    valid = authenticated_client.headers["authorization"].split(" ", 1)[1]
    tampered = valid[:-1] + ("a" if valid[-1] != "a" else "b")
    missing_subject = jwt.encode(
        {"iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
        secret,
        algorithm="HS256",
    )
    wrong_algorithm = jwt.encode(
        {
            "sub": registered_user["user_id"],
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        secret,
        algorithm="HS384",
    )
    for token in (expired, tampered, missing_subject, wrong_algorithm):
        response = authenticated_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401

    response = authenticated_client.get("/api/auth/me")
    assert response.status_code == 200

    from app.persistence.database import connect

    with connect(app.state.persistence.database_path) as connection:
        connection.execute("UPDATE users SET is_active = 0 WHERE id = ?", (registered_user["user_id"],))
        connection.commit()
    assert authenticated_client.get("/api/auth/me").status_code == 401


def test_protected_routes_require_authentication() -> None:
    client = TestClient(app)
    requests = (
        ("post", "/documents/upload"),
        ("get", "/documents"),
        ("get", "/documents/unknown"),
        ("get", "/documents/unknown/status"),
        ("post", "/indexes/rebuild"),
        ("get", "/indexes/status"),
        ("get", "/evaluation/metrics"),
        ("post", "/qa"),
    )
    for method, path in requests:
        response = getattr(client, method)(path)
        assert response.status_code == 401, (method, path, response.json())


def test_authentication_rate_limit_and_security_headers() -> None:
    client = TestClient(app)
    for index in range(5):
        response = client.post(
            "/api/auth/login",
            json={"email": f"missing-{index}@example.com", "password": "Strongpass123"},
        )
        assert response.status_code == 401

    limited = client.post(
        "/api/auth/login",
        json={"email": "missing-final@example.com", "password": "Strongpass123"},
    )
    assert limited.status_code == 429
    assert limited.json()["detail"] == "Too many authentication attempts"
    assert limited.headers["x-content-type-options"] == "nosniff"
    assert limited.headers["x-frame-options"] == "DENY"
    assert limited.headers["referrer-policy"] == "no-referrer"
