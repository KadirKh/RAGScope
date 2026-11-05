from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

import faiss

from ..ingestion.chunker import TextChunk
from ..persistence.repository import DocumentRepository, IndexManifest
from .hybrid_search import HybridSearch

logger = logging.getLogger(__name__)

INDEX_FORMAT_VERSION = 1
CHUNKER_VERSION = "text-chunk-v1"
TOKENIZER_VERSION = "unicode-word-lower-v1"


class IndexPersistenceError(RuntimeError):
    """Raised when a persisted retrieval generation cannot be used safely."""


def chunk_catalog_hash(chunks: list[TextChunk]) -> str:
    payload = [
        {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "filename": chunk.filename,
            "page_number": chunk.page_number,
            "text": chunk.text,
        }
        for chunk in chunks
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class IndexGenerationStore:
    def __init__(
        self,
        data_dir: str | Path,
        repository: DocumentRepository,
        owner_id: str | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.repository = repository
        self.owner_id = owner_id
        if owner_id is not None:
            UUID(owner_id)
            if self.repository.user_by_id(owner_id) is None:
                raise IndexPersistenceError("Index owner does not exist")
            self.generations_dir = (
                self.data_dir / "indexes" / "users" / owner_id / "generations"
            )
        else:
            self.generations_dir = self.data_dir / "indexes" / "generations"
        self.generations_dir.mkdir(parents=True, exist_ok=True)

    def restore_or_rebuild(
        self,
        hybrid: HybridSearch,
        chunks: list[TextChunk],
    ) -> None:
        if not chunks:
            manifest = self.repository.active_index_manifest(self.owner_id)
            if manifest is not None:
                self.repository.mark_index_manifest_invalid(
                    manifest.generation_id, "No active chunks", self.owner_id
                )
            self._load_empty(hybrid)
            return
        manifest = self.repository.active_index_manifest(self.owner_id)
        if manifest is not None:
            try:
                self._restore(hybrid, chunks, manifest)
                return
            except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Ignoring invalid retrieval index generation: generation=%s reason=%s",
                    manifest.generation_id,
                    type(exc).__name__,
                )
                self.repository.mark_index_manifest_invalid(
                    manifest.generation_id, "Index validation failed", self.owner_id
                )
        hybrid.semantic_search.store._index = faiss.IndexFlatIP(
            hybrid.semantic_search.store.dimension
        )
        hybrid.semantic_search.store._chunks = []
        hybrid.bm25_retriever._replace_chunks([])
        hybrid.index_chunks(chunks)
        self.save_generation(hybrid, chunks)

    def save_generation(self, hybrid: HybridSearch, chunks: list[TextChunk]) -> None:
        self._validate_runtime_chunks(hybrid, chunks)
        generation_id = uuid4().hex
        staging = self.generations_dir / f".staging-{generation_id}"
        final = self.generations_dir / generation_id
        staging.mkdir(parents=True)
        model = _embedding_model(hybrid)
        dimension = hybrid.semantic_search.store.dimension
        catalog_hash = chunk_catalog_hash(chunks)
        manifest_data = {
            "generation_id": generation_id,
            "index_format_version": INDEX_FORMAT_VERSION,
            "chunk_ids": [chunk.chunk_id for chunk in chunks],
            "chunk_catalog_hash": catalog_hash,
            "embedding_model": model,
            "embedding_dimension": dimension,
            "vector_count": len(chunks),
            "index_type": "IndexFlatIP",
            "metric": "inner_product",
            "chunker_version": CHUNKER_VERSION,
            "tokenizer_version": TOKENIZER_VERSION,
        }
        try:
            self.repository.create_index_manifest(
                generation_id=generation_id,
                owner_id=self.owner_id,
                directory=str(final.relative_to(self.data_dir)),
                chunk_catalog_hash=catalog_hash,
                embedding_model=model,
                embedding_dimension=dimension,
                chunker_version=CHUNKER_VERSION,
                tokenizer_version=TOKENIZER_VERSION,
            )
            index_path = staging / "faiss.index"
            faiss.write_index(hybrid.semantic_search.store._index, str(index_path))
            _atomic_json_write(staging / "manifest.json", manifest_data)
            self._validate_files(staging, manifest_data, chunks, dimension, model)
            os.replace(staging, final)
            self.repository.activate_index_manifest(generation_id, self.owner_id)
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
            if self.repository.active_index_manifest(self.owner_id) is None:
                logger.warning("Retrieval index generation save failed: category=%s", type(exc).__name__)
            try:
                self.repository.mark_index_manifest_invalid(
                    generation_id, "Index generation failed", self.owner_id
                )
            except (OSError, RuntimeError, ValueError, sqlite3.Error):
                logger.warning("Could not mark failed retrieval generation invalid")
            shutil.rmtree(staging, ignore_errors=True)
            shutil.rmtree(final, ignore_errors=True)
            raise IndexPersistenceError("Retrieval index generation could not be saved") from exc

    def _restore(
        self,
        hybrid: HybridSearch,
        chunks: list[TextChunk],
        manifest: IndexManifest,
    ) -> None:
        if manifest.owner_id != self.owner_id:
            raise ValueError("Index owner mismatch")
        data_root = self.data_dir.resolve()
        directory = (self.data_dir / manifest.directory).resolve()
        if data_root not in directory.parents:
            raise ValueError("Index generation path is outside the data directory")
        manifest_path = directory / "manifest.json"
        index_path = directory / "faiss.index"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        ordered_chunks = self._ordered_chunks(data, chunks)
        self._validate_manifest(data, manifest, ordered_chunks, hybrid)
        index = faiss.read_index(str(index_path))
        self._validate_files(
            directory,
            data,
            ordered_chunks,
            hybrid.semantic_search.store.dimension,
            _embedding_model(hybrid),
            index=index,
        )
        hybrid.semantic_search._load_index(index, ordered_chunks)
        hybrid.bm25_retriever._replace_chunks(ordered_chunks)

    @staticmethod
    def _ordered_chunks(
        data: dict[str, object], chunks: list[TextChunk]
    ) -> list[TextChunk]:
        chunk_ids = data.get("chunk_ids")
        if not isinstance(chunk_ids, list) or not all(
            isinstance(chunk_id, str) for chunk_id in chunk_ids
        ):
            raise ValueError("Index manifest has invalid chunk IDs")
        by_id = {chunk.chunk_id: chunk for chunk in chunks}
        if len(by_id) != len(chunks) or set(chunk_ids) != set(by_id):
            raise ValueError("Index chunk catalog does not match stored chunks")
        return [by_id[chunk_id] for chunk_id in chunk_ids]

    def _validate_manifest(
        self,
        data: dict[str, object],
        database_manifest: IndexManifest,
        chunks: list[TextChunk],
        hybrid: HybridSearch,
    ) -> None:
        expected_ids = [chunk.chunk_id for chunk in chunks]
        if data.get("generation_id") != database_manifest.generation_id:
            raise ValueError("Index generation ID mismatch")
        if data.get("index_format_version") != INDEX_FORMAT_VERSION:
            raise ValueError("Unsupported index format")
        if data.get("chunk_ids") != expected_ids:
            raise ValueError("Index chunk ordering mismatch")
        if data.get("chunk_catalog_hash") != chunk_catalog_hash(chunks):
            raise ValueError("Index chunk catalog mismatch")
        if data.get("chunk_catalog_hash") != database_manifest.chunk_catalog_hash:
            raise ValueError("Database manifest catalog mismatch")
        expected_model = _embedding_model(hybrid)
        expected_dimension = hybrid.semantic_search.store.dimension
        if data.get("embedding_model") != expected_model:
            raise ValueError("Embedding model mismatch")
        if database_manifest.embedding_model != expected_model:
            raise ValueError("Database embedding model mismatch")
        if data.get("embedding_dimension") != expected_dimension:
            raise ValueError("Embedding dimension mismatch")
        if database_manifest.embedding_dimension != expected_dimension:
            raise ValueError("Database embedding dimension mismatch")
        if data.get("vector_count") != len(chunks):
            raise ValueError("Index vector count mismatch")
        if data.get("index_type") != "IndexFlatIP" or data.get("metric") != "inner_product":
            raise ValueError("Unsupported FAISS index type")
        if data.get("chunker_version") != CHUNKER_VERSION:
            raise ValueError("Chunker version mismatch")
        if data.get("tokenizer_version") != TOKENIZER_VERSION:
            raise ValueError("Tokenizer version mismatch")

    def _validate_files(
        self,
        directory: Path,
        data: dict[str, object],
        chunks: list[TextChunk],
        dimension: int,
        model: str,
        *,
        index=None,
    ) -> None:
        if index is None:
            index = faiss.read_index(str(directory / "faiss.index"))
        if index.d != dimension or index.ntotal != len(chunks):
            raise ValueError("FAISS index dimensions or vector count are invalid")
        if data.get("embedding_model") != model:
            raise ValueError("Embedding model mismatch")

    @staticmethod
    def _validate_runtime_chunks(hybrid: HybridSearch, chunks: list[TextChunk]) -> None:
        expected = [chunk.chunk_id for chunk in chunks]
        dense = [chunk.chunk_id for chunk in hybrid.semantic_search.store._chunks]
        bm25 = [chunk.chunk_id for chunk in hybrid.bm25_retriever._chunks]
        if dense != expected or bm25 != expected:
            raise IndexPersistenceError("Dense and BM25 chunks do not match persisted catalog")

    @staticmethod
    def _load_empty(hybrid: HybridSearch) -> None:
        hybrid.semantic_search._load_index(
            faiss.IndexFlatIP(hybrid.semantic_search.store.dimension), []
        )
        hybrid.bm25_retriever._replace_chunks([])


def _embedding_model(hybrid: HybridSearch) -> str:
    encoder = hybrid.semantic_search.encoder
    model_name = getattr(encoder, "model_name", None)
    if isinstance(model_name, str):
        return model_name
    encoder_type = type(encoder)
    return f"{encoder_type.__module__}.{encoder_type.__qualname__}"


def _atomic_json_write(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temporary, path)
