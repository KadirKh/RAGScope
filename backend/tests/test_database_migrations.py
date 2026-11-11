from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.auth import password_hash
from app.persistence import DocumentRepository
from app.persistence.database import SCHEMA_VERSION


def _create_legacy_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE documents (
                document_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                page_count INTEGER NOT NULL DEFAULT 0,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                processed_at TEXT,
                error TEXT
            );
            CREATE TABLE chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                chunk_ordinal INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE index_manifests (
                generation_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                directory TEXT NOT NULL,
                chunk_catalog_hash TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                embedding_dimension INTEGER NOT NULL,
                chunker_version TEXT NOT NULL,
                tokenizer_version TEXT NOT NULL,
                created_at TEXT NOT NULL,
                activated_at TEXT,
                error TEXT
            );
            INSERT INTO users VALUES (
                '00000000-0000-4000-8000-000000000001',
                'existing@example.com',
                'existing-hash',
                1,
                '2026-01-01T00:00:00+00:00'
            );
            INSERT INTO documents VALUES (
                'legacy-document',
                'legacy.pdf',
                'documents/legacy.pdf',
                'processed',
                1,
                1,
                3,
                'abc',
                '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00',
                NULL
            );
            """
        )


def test_fresh_database_initialization_creates_owner_columns_and_indexes(
    tmp_path: Path,
) -> None:
    repository = DocumentRepository(tmp_path / "fresh.sqlite3")

    repository.initialize()

    with sqlite3.connect(repository.database_path) as connection:
        document_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(documents)")
        }
        manifest_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(index_manifests)")
        }
        indexes = {
            row[1]
            for row in connection.execute("PRAGMA index_list(documents)")
        } | {
            row[1]
            for row in connection.execute("PRAGMA index_list(index_manifests)")
        }
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert "owner_id" in document_columns
    assert "owner_id" in manifest_columns
    assert "idx_documents_owner" in indexes
    assert "idx_index_manifests_owner_status" in indexes
    assert version == SCHEMA_VERSION


def test_legacy_database_migration_preserves_users_documents_and_null_ownership(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "legacy.sqlite3"
    _create_legacy_database(database_path)
    repository = DocumentRepository(database_path)

    repository.initialize()
    repository.initialize()

    user = repository.user_by_id("00000000-0000-4000-8000-000000000001")
    document = repository.get("legacy-document")
    assert user is not None
    assert user.email == "existing@example.com"
    assert user.password_hash == "existing-hash"
    assert document is not None
    assert document.owner_id is None
    assert document.filename == "legacy.pdf"
    assert repository.list_all_for_user(user.user_id) == []

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        manifest_indexes = {
            row[1] for row in connection.execute("PRAGMA index_list(index_manifests)")
        }
    assert "idx_index_manifests_owner_status" in manifest_indexes


def test_existing_user_can_authenticate_after_migration(
    tmp_path: Path, monkeypatch
) -> None:
    import app.main as main_module
    from app.main import app
    from fastapi.testclient import TestClient

    database_path = tmp_path / "legacy-auth.sqlite3"
    _create_legacy_database(database_path)
    repository = DocumentRepository(database_path)
    repository.initialize()
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (
                password_hash.hash("Strongpass123"),
                "00000000-0000-4000-8000-000000000001",
            ),
        )
        connection.commit()

    previous_repository = app.state.persistence
    app.state.persistence = repository
    monkeypatch.setattr(main_module, "DATABASE_PATH", database_path)
    monkeypatch.setattr(main_module, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", tmp_path / "data" / "documents")
    try:
        with TestClient(app) as client:
            login = client.post(
                "/api/auth/login",
                json={"email": "existing@example.com", "password": "Strongpass123"},
            )
            assert login.status_code == 200
            token = login.json()["access_token"]
            me = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert me.status_code == 200
            assert me.json()["email"] == "existing@example.com"
            assert client.post(
                "/api/auth/login",
                json={"email": "existing@example.com", "password": "wrong-password"},
            ).status_code == 401
    finally:
        app.state.persistence = previous_repository
