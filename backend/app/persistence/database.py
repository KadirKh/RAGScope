from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 2


@contextmanager
def connect(database_path: str | Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(database_path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
    finally:
        connection.close()


def initialize_schema(database_path: str | Path) -> None:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                document_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL CHECK (
                    status IN ('processing', 'processed', 'failed', 'deleted')
                ),
                page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
                chunk_count INTEGER NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
                size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                processed_at TEXT,
                error TEXT
            );

            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                page_number INTEGER NOT NULL CHECK (page_number >= 1),
                chunk_ordinal INTEGER NOT NULL CHECK (chunk_ordinal >= 0),
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (document_id) REFERENCES documents(document_id)
                    ON DELETE CASCADE,
                UNIQUE (document_id, page_number, chunk_ordinal)
            );

            CREATE TABLE IF NOT EXISTS index_manifests (
                generation_id TEXT PRIMARY KEY,
                owner_id TEXT REFERENCES users(id),
                status TEXT NOT NULL CHECK (
                    status IN ('staged', 'active', 'retired', 'invalid')
                ),
                directory TEXT NOT NULL,
                chunk_catalog_hash TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                embedding_dimension INTEGER NOT NULL CHECK (embedding_dimension > 0),
                chunker_version TEXT NOT NULL,
                tokenizer_version TEXT NOT NULL,
                created_at TEXT NOT NULL,
                activated_at TEXT,
                error TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_documents_status
                ON documents(status);
            CREATE INDEX IF NOT EXISTS idx_chunks_document
                ON chunks(document_id);

            """,
        )
        connection.execute(
            """
            INSERT INTO app_metadata(key, value)
            VALUES ('schema_version', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(SCHEMA_VERSION),),
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(documents)").fetchall()
        }
        if "owner_id" not in columns:
            connection.execute("ALTER TABLE documents ADD COLUMN owner_id TEXT REFERENCES users(id)")
        manifest_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(index_manifests)").fetchall()
        }
        if "owner_id" not in manifest_columns:
            connection.execute(
                "ALTER TABLE index_manifests ADD COLUMN owner_id TEXT REFERENCES users(id)"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_documents_owner ON documents(owner_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_index_manifests_owner_status "
            "ON index_manifests(owner_id, status)"
        )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
