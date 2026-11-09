from __future__ import annotations

import os

import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-key-with-32-characters")

from app.core.auth import create_access_token
from app.main import app
from app.persistence import DocumentRepository
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolate_application_storage(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep endpoint tests away from the developer's configured data directory."""
    import app.main as main_module

    isolated_data_dir = tmp_path_factory.mktemp("ragscope-storage")
    isolated_database_path = isolated_data_dir / "ragscope.sqlite3"
    isolated_documents_dir = isolated_data_dir / "documents"
    previous_repository = app.state.persistence
    previous_status = app.state.document_status
    previous_user_retrievers = app.state.user_retrievers
    previous_user_operation_locks = app.state.user_operation_locks
    previous_test_user_id = getattr(app.state, "test_user_id", None)
    app.state.auth_rate_limiter.clear()

    monkeypatch.setattr(main_module, "DATA_DIR", isolated_data_dir)
    monkeypatch.setattr(main_module, "DATABASE_PATH", isolated_database_path)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", isolated_documents_dir)
    monkeypatch.setattr(
        main_module,
        "EVALUATION_METRICS_PATH",
        isolated_data_dir / "evaluation" / "metrics.json",
    )
    app.state.persistence = DocumentRepository(isolated_database_path)
    app.state.document_status = {}
    app.state.user_retrievers = {}
    app.state.user_operation_locks = {}
    app.state.test_user_id = None

    assert app.state.persistence.database_path != main_module.SETTINGS.resolved_database_path
    assert isolated_data_dir != main_module.SETTINGS.data_dir

    try:
        yield
    finally:
        app.state.persistence = previous_repository
        app.state.document_status = previous_status
        app.state.user_retrievers = previous_user_retrievers
        app.state.user_operation_locks = previous_user_operation_locks
        app.state.test_user_id = previous_test_user_id


@pytest.fixture
def registered_user() -> dict[str, str]:
    user = app.state.persistence.create_user(
        "00000000-0000-4000-8000-000000000001",
        "test@example.com",
        "unused-test-hash",
    )
    return {"user_id": user.user_id, "email": user.email}


@pytest.fixture
def authenticated_client(registered_user: dict[str, str]) -> TestClient:
    app.state.test_user_id = registered_user["user_id"]
    token = create_access_token(registered_user["user_id"])
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})
