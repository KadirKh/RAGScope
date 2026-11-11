from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..ingestion.chunker import TextChunk
from .database import connect, initialize_schema


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class PersistentDocument:
    document_id: str
    filename: str
    stored_path: str
    status: str
    page_count: int
    chunk_count: int
    size_bytes: int
    sha256: str
    created_at: str
    updated_at: str
    processed_at: str | None
    error: str | None
    owner_id: str | None


@dataclass(frozen=True)
class PersistentUser:
    user_id: str
    email: str
    password_hash: str
    is_active: bool
    created_at: str


@dataclass(frozen=True)
class IndexManifest:
    generation_id: str
    owner_id: str | None
    status: str
    directory: str
    chunk_catalog_hash: str
    embedding_model: str
    embedding_dimension: int
    chunker_version: str
    tokenizer_version: str
    created_at: str
    activated_at: str | None
    error: str | None


class DocumentRepository:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)

    def initialize(self) -> None:
        initialize_schema(self.database_path)

    def create_processing(
        self,
        *,
        document_id: str,
        filename: str,
        stored_path: str,
        size_bytes: int,
        sha256: str,
        owner_id: str | None = None,
    ) -> None:
        timestamp = utc_now()
        if owner_id is not None and self.user_by_id(owner_id) is None:
            raise ValueError("Document owner does not exist")
        with connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO documents (
                    document_id, filename, stored_path, status, size_bytes,
                    sha256, created_at, updated_at, owner_id
                ) VALUES (?, ?, ?, 'processing', ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    filename,
                    stored_path,
                    size_bytes,
                    sha256,
                    timestamp,
                    timestamp,
                    owner_id,
                ),
            )
            connection.commit()

    def store_chunks(
        self,
        document_id: str,
        chunks: Iterable[TextChunk],
        page_count: int | None = None,
    ) -> None:
        chunk_list = list(chunks)
        timestamp = utc_now()
        with connect(self.database_path) as connection:
            connection.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            connection.executemany(
                """
                INSERT INTO chunks (
                    chunk_id, document_id, filename, page_number,
                    chunk_ordinal, text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        chunk.chunk_id,
                        chunk.document_id,
                        chunk.filename,
                        chunk.page_number,
                        _chunk_ordinal(chunk.chunk_id),
                        chunk.text,
                        timestamp,
                    )
                    for chunk in chunk_list
                ],
            )
            connection.execute(
                """
                UPDATE documents
                SET page_count = ?, chunk_count = ?, updated_at = ?
                WHERE document_id = ?
                """,
                (
                    page_count if page_count is not None else len(
                        {chunk.page_number for chunk in chunk_list}
                    ),
                    len(chunk_list),
                    timestamp,
                    document_id,
                ),
            )
            connection.commit()

    def mark_processed(self, document_id: str) -> None:
        timestamp = utc_now()
        with connect(self.database_path) as connection:
            connection.execute(
                """
                UPDATE documents
                SET status = 'processed', processed_at = ?, updated_at = ?, error = NULL
                WHERE document_id = ?
                """,
                (timestamp, timestamp, document_id),
            )
            connection.commit()

    def mark_failed(self, document_id: str, error: str) -> None:
        timestamp = utc_now()
        with connect(self.database_path) as connection:
            connection.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            connection.execute(
                """
                UPDATE documents
                SET status = 'failed', page_count = 0, chunk_count = 0,
                    processed_at = NULL, updated_at = ?, error = ?
                WHERE document_id = ?
                """,
                (timestamp, error, document_id),
            )
            connection.commit()

    def get(self, document_id: str) -> PersistentDocument | None:
        self.initialize()
        with connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
        return _document_from_row(row) if row else None

    def list_all(self, *, newest_first: bool = False) -> list[PersistentDocument]:
        self.initialize()
        with connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY created_at "
                + ("DESC, document_id DESC" if newest_first else "ASC, document_id ASC")
            ).fetchall()
        return [_document_from_row(row) for row in rows]

    def create_user(self, user_id: str, email: str, password_hash: str) -> PersistentUser:
        timestamp = utc_now()
        self.initialize()
        with connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, email, password_hash, timestamp),
            )
            connection.commit()
        return PersistentUser(user_id, email, password_hash, True, timestamp)

    def list_users(self) -> list[PersistentUser]:
        self.initialize()
        with connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM users ORDER BY id"
            ).fetchall()
        return [_user_from_row(row) for row in rows]

    def user_by_email(self, email: str) -> PersistentUser | None:
        self.initialize()
        with connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return _user_from_row(row) if row else None

    def user_by_id(self, user_id: str) -> PersistentUser | None:
        self.initialize()
        with connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user_from_row(row) if row else None

    def list_all_for_user(
        self, owner_id: str, *, newest_first: bool = False
    ) -> list[PersistentDocument]:
        self.initialize()
        order = "DESC, document_id DESC" if newest_first else "ASC, document_id ASC"
        with connect(self.database_path) as connection:
            rows = connection.execute(
                f"SELECT * FROM documents WHERE owner_id = ? ORDER BY created_at {order}",
                (owner_id,),
            ).fetchall()
        return [_document_from_row(row) for row in rows]

    def chunks_for_document(self, document_id: str) -> list[TextChunk]:
        self.initialize()
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT document_id, filename, page_number, chunk_id, text
                FROM chunks
                WHERE document_id = ?
                ORDER BY page_number, chunk_ordinal
                """,
                (document_id,),
            ).fetchall()
        return [
            TextChunk(
                document_id=row["document_id"],
                filename=row["filename"],
                page_number=row["page_number"],
                chunk_id=row["chunk_id"],
                text=row["text"],
            )
            for row in rows
        ]

    def all_active_chunks(self) -> list[TextChunk]:
        self.initialize()
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT c.document_id, c.filename, c.page_number, c.chunk_id, c.text
                FROM chunks AS c
                JOIN documents AS d ON d.document_id = c.document_id
                WHERE d.status = 'processed'
                ORDER BY c.document_id, c.page_number, c.chunk_ordinal
                """
            ).fetchall()
        return [
            TextChunk(
                document_id=row["document_id"],
                filename=row["filename"],
                page_number=row["page_number"],
                chunk_id=row["chunk_id"],
                text=row["text"],
            )
            for row in rows
        ]

    def all_active_chunks_for_user(self, owner_id: str) -> list[TextChunk]:
        self.initialize()
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT c.document_id, c.filename, c.page_number, c.chunk_id, c.text
                FROM chunks AS c JOIN documents AS d ON d.document_id = c.document_id
                WHERE d.status = 'processed' AND d.owner_id = ?
                ORDER BY c.document_id, c.page_number, c.chunk_ordinal
                """,
                (owner_id,),
            ).fetchall()
        return [
            TextChunk(row["document_id"], row["filename"], row["page_number"], row["chunk_id"], row["text"])
            for row in rows
        ]

    def remove(self, document_id: str) -> None:
        with connect(self.database_path) as connection:
            connection.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
            connection.commit()

    def delete_document(self, document_id: str) -> PersistentDocument | None:
        self.initialize()
        with connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            if row is None:
                return None
            connection.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
            connection.commit()
        return _document_from_row(row)

    def create_index_manifest(
        self,
        *,
        generation_id: str,
        owner_id: str | None = None,
        directory: str,
        chunk_catalog_hash: str,
        embedding_model: str,
        embedding_dimension: int,
        chunker_version: str,
        tokenizer_version: str,
    ) -> None:
        timestamp = utc_now()
        if owner_id is not None and self.user_by_id(owner_id) is None:
            raise ValueError("Index owner does not exist")
        with connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO index_manifests (
                    generation_id, owner_id, status, directory, chunk_catalog_hash,
                    embedding_model, embedding_dimension, chunker_version,
                    tokenizer_version, created_at
                ) VALUES (?, ?, 'staged', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    generation_id,
                    owner_id,
                    directory,
                    chunk_catalog_hash,
                    embedding_model,
                    embedding_dimension,
                    chunker_version,
                    tokenizer_version,
                    timestamp,
                ),
            )
            connection.commit()

    def activate_index_manifest(self, generation_id: str, owner_id: str | None = None) -> None:
        timestamp = utc_now()
        with connect(self.database_path) as connection:
            connection.execute(
                """
                UPDATE index_manifests
                SET status = 'retired'
                WHERE status = 'active' AND owner_id IS ? AND generation_id != ?
                """,
                (owner_id, generation_id),
            )
            updated = connection.execute(
                """
                UPDATE index_manifests
                SET status = 'active', activated_at = ?, error = NULL
                WHERE generation_id = ? AND owner_id IS ? AND status = 'staged'
                """,
                (timestamp, generation_id, owner_id),
            )
            if updated.rowcount != 1:
                raise ValueError(f"Index manifest is not staged: {generation_id}")
            connection.commit()

    def mark_index_manifest_invalid(
        self, generation_id: str, error: str, owner_id: str | None = None
    ) -> None:
        with connect(self.database_path) as connection:
            connection.execute(
                """
                UPDATE index_manifests
                SET status = 'invalid', error = ?
                WHERE generation_id = ? AND owner_id IS ?
                """,
                (error, generation_id, owner_id),
            )
            connection.commit()

    def active_index_manifest(self, owner_id: str | None = None) -> IndexManifest | None:
        self.initialize()
        with connect(self.database_path) as connection:
            if owner_id is None:
                query = """
                SELECT * FROM index_manifests
                WHERE status = 'active' AND owner_id IS NULL
                ORDER BY activated_at DESC, generation_id DESC
                LIMIT 1
                """
                row = connection.execute(query).fetchone()
                if row is None:
                    row = connection.execute(
                        """
                        SELECT * FROM index_manifests
                        WHERE status = 'active'
                        ORDER BY activated_at DESC, generation_id DESC
                        LIMIT 1
                        """
                    ).fetchone()
            else:
                row = connection.execute(
                    """
                    SELECT * FROM index_manifests
                    WHERE status = 'active' AND owner_id = ?
                    ORDER BY activated_at DESC, generation_id DESC
                    LIMIT 1
                    """,
                    (owner_id,),
                ).fetchone()
        return _index_manifest_from_row(row) if row else None


def _chunk_ordinal(chunk_id: str) -> int:
    try:
        return int(chunk_id.rsplit("-c", 1)[1])
    except (IndexError, ValueError) as exc:
        raise ValueError(f"Invalid chunk ID: {chunk_id}") from exc


def _document_from_row(row: sqlite3.Row) -> PersistentDocument:
    return PersistentDocument(
        document_id=row["document_id"],
        filename=row["filename"],
        stored_path=row["stored_path"],
        status=row["status"],
        page_count=row["page_count"],
        chunk_count=row["chunk_count"],
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        processed_at=row["processed_at"],
        error=row["error"],
        owner_id=row["owner_id"],
    )


def _user_from_row(row: sqlite3.Row) -> PersistentUser:
    return PersistentUser(
        user_id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
    )


def _index_manifest_from_row(row: sqlite3.Row) -> IndexManifest:
    return IndexManifest(
        generation_id=row["generation_id"],
        owner_id=row["owner_id"],
        status=row["status"],
        directory=row["directory"],
        chunk_catalog_hash=row["chunk_catalog_hash"],
        embedding_model=row["embedding_model"],
        embedding_dimension=row["embedding_dimension"],
        chunker_version=row["chunker_version"],
        tokenizer_version=row["tokenizer_version"],
        created_at=row["created_at"],
        activated_at=row["activated_at"],
        error=row["error"],
    )
