from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import ClassVar

import numpy as np
from app.core.auth import create_access_token
from app.generation.rag_pipeline import RAGPipeline
from app.ingestion.chunker import TextChunk
from app.main import app
from app.persistence import DocumentRepository
from app.retrieval.bm25_retriever import BM25Retriever
from app.retrieval.hybrid_search import HybridSearch
from app.retrieval.index_persistence import IndexGenerationStore
from app.retrieval.search import SemanticSearch
from fastapi.testclient import TestClient


class UserEncoder:
    dimension = 3
    model_name = "user-isolation-test-encoder"
    calls: ClassVar[int] = 0

    def encode(self, texts: list[str]) -> np.ndarray:
        type(self).calls += 1
        return np.asarray(
            [
                [1.0, 0.0, 0.0] if "alpha" in text else [0.0, 1.0, 0.0]
                for text in texts
            ],
            dtype=np.float32,
        )


def _hybrid() -> HybridSearch:
    return HybridSearch(
        semantic_search=SemanticSearch(encoder=UserEncoder()),
        bm25_retriever=BM25Retriever(),
    )


def _chunks(user_id: str, text: str) -> list[TextChunk]:
    return [
        TextChunk(
            f"{user_id}-doc",
            f"{user_id}.pdf",
            1,
            f"{user_id}-doc-p1-c0",
            text,
        )
    ]


def _repository(tmp_path: Path) -> DocumentRepository:
    repository = DocumentRepository(tmp_path / "ragscope.sqlite3")
    repository.initialize()
    repository.create_user("00000000-0000-4000-8000-000000000001", "a@example.com", "hash")
    repository.create_user("00000000-0000-4000-8000-000000000002", "b@example.com", "hash")
    return repository


def test_user_generations_are_durable_and_isolated(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    user_a = "00000000-0000-4000-8000-000000000001"
    user_b = "00000000-0000-4000-8000-000000000002"
    chunks_a = _chunks(user_a, "alpha private evidence")
    chunks_b = _chunks(user_b, "beta private evidence")

    store_a = IndexGenerationStore(tmp_path, repository, user_a)
    store_b = IndexGenerationStore(tmp_path, repository, user_b)
    first_a = _hybrid()
    first_b = _hybrid()
    first_a.index_chunks(chunks_a)
    first_b.index_chunks(chunks_b)
    store_a.save_generation(first_a, chunks_a)
    store_b.save_generation(first_b, chunks_b)

    manifest_a = repository.active_index_manifest(user_a)
    manifest_b = repository.active_index_manifest(user_b)
    assert manifest_a is not None and manifest_b is not None
    assert manifest_a.owner_id == user_a
    assert manifest_b.owner_id == user_b
    assert manifest_a.directory != manifest_b.directory
    assert user_a in manifest_a.directory and user_b in manifest_b.directory

    restored_a = _hybrid()
    restored_b = _hybrid()
    store_a.restore_or_rebuild(restored_a, chunks_a)
    store_b.restore_or_rebuild(restored_b, chunks_b)
    assert {result.document_id for result in restored_a.search("private", 5)} == {
        f"{user_a}-doc"
    }
    assert {result.document_id for result in restored_b.search("private", 5)} == {
        f"{user_b}-doc"
    }


def test_user_generation_recovers_after_missing_files_without_touching_other_user(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    user_a = "00000000-0000-4000-8000-000000000001"
    user_b = "00000000-0000-4000-8000-000000000002"
    chunks_a = _chunks(user_a, "alpha private evidence")
    chunks_b = _chunks(user_b, "beta private evidence")
    store_a = IndexGenerationStore(tmp_path, repository, user_a)
    store_b = IndexGenerationStore(tmp_path, repository, user_b)
    for store, chunks in ((store_a, chunks_a), (store_b, chunks_b)):
        hybrid = _hybrid()
        hybrid.index_chunks(chunks)
        store.save_generation(hybrid, chunks)

    manifest_a = repository.active_index_manifest(user_a)
    manifest_b = repository.active_index_manifest(user_b)
    assert manifest_a is not None and manifest_b is not None
    (tmp_path / manifest_a.directory / "faiss.index").unlink()

    recovered_a = _hybrid()
    recovered_b = _hybrid()
    UserEncoder.calls = 0
    store_a.restore_or_rebuild(recovered_a, chunks_a)
    store_b.restore_or_rebuild(recovered_b, chunks_b)
    assert UserEncoder.calls > 0
    assert recovered_a.search("alpha", 1)[0].document_id == f"{user_a}-doc"
    assert recovered_b.search("beta", 1)[0].document_id == f"{user_b}-doc"
    assert repository.active_index_manifest(user_b).generation_id == manifest_b.generation_id


def test_independent_user_generation_writes_can_run_concurrently(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    users = (
        ("00000000-0000-4000-8000-000000000001", "alpha private evidence"),
        ("00000000-0000-4000-8000-000000000002", "beta private evidence"),
    )

    def save(user_id: str, text: str) -> str:
        chunks = _chunks(user_id, text)
        hybrid = _hybrid()
        hybrid.index_chunks(chunks)
        store = IndexGenerationStore(tmp_path, repository, user_id)
        store.save_generation(hybrid, chunks)
        return repository.active_index_manifest(user_id).generation_id

    with ThreadPoolExecutor(max_workers=2) as executor:
        generation_ids = list(executor.map(lambda item: save(*item), users))

    assert len(set(generation_ids)) == 2
    assert all(repository.active_index_manifest(user_id) is not None for user_id, _ in users)


def test_two_user_retrieval_remains_isolated_after_application_restart(
    tmp_path: Path, monkeypatch
) -> None:
    import app.main as main_module

    repository = _repository(tmp_path)
    user_a = "00000000-0000-4000-8000-000000000001"
    user_b = "00000000-0000-4000-8000-000000000002"
    data_dir = tmp_path / "data"
    documents_dir = data_dir / "documents"
    documents_dir.mkdir(parents=True)
    for user_id, text in (
        (user_a, "alpha private evidence"),
        (user_b, "beta private evidence"),
    ):
        document_id = f"{user_id}-doc"
        content = b"%PDF-1.7 isolated test fixture"
        path = documents_dir / f"{document_id}.pdf"
        path.write_bytes(content)
        repository.create_processing(
            document_id=document_id,
            filename=f"{user_id}.pdf",
            stored_path=f"documents/{document_id}.pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            owner_id=user_id,
        )
        repository.store_chunks(document_id, _chunks(user_id, text), page_count=1)
        repository.mark_processed(document_id)

    class Generator:
        def generate(self, prompt: str) -> str:
            return "The private evidence is available. [S1]"

    previous_repository = app.state.persistence
    previous_pipeline = app.state.rag_pipeline
    previous_retrievers = app.state.user_retrievers
    app.state.persistence = repository
    app.state.rag_pipeline = RAGPipeline(_hybrid(), Generator())
    app.state.user_retrievers = {}
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", documents_dir)
    try:
        token_a = create_access_token(user_a)
        token_b = create_access_token(user_b)
        with TestClient(app) as client:
            response_a = client.post(
                "/qa",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"question": "private evidence"},
            )
            response_b = client.post(
                "/qa",
                headers={"Authorization": f"Bearer {token_b}"},
                json={"question": "private evidence"},
            )
            assert response_a.json()["sources"][0]["document_id"] == f"{user_a}-doc"
            assert response_b.json()["sources"][0]["document_id"] == f"{user_b}-doc"

        app.state.rag_pipeline = RAGPipeline(_hybrid(), Generator())
        app.state.user_retrievers = {}
        with TestClient(app) as restarted:
            response_a = restarted.post(
                "/qa",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"question": "private evidence"},
            )
            response_b = restarted.post(
                "/qa",
                headers={"Authorization": f"Bearer {token_b}"},
                json={"question": "private evidence"},
            )
            assert response_a.json()["sources"][0]["document_id"] == f"{user_a}-doc"
            assert response_b.json()["sources"][0]["document_id"] == f"{user_b}-doc"
    finally:
        app.state.persistence = previous_repository
        app.state.rag_pipeline = previous_pipeline
        app.state.user_retrievers = previous_retrievers
