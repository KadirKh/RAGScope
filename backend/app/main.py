import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import faiss
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .core.auth import (
    create_access_token,
    current_user,
    normalize_email,
    password_hash,
    validate_password,
)
from .core.config import get_settings
from .core.rate_limit import InMemoryRateLimiter
from .generation.llm_client import LLMClientError
from .generation.rag_pipeline import (
    InvalidCitationError,
    NoEvidenceError,
    RAGPipeline,
    RetrievalError,
)
from .ingestion.chunker import chunk_pages
from .ingestion.pdf_loader import load_pdf
from .persistence import DocumentRepository, PersistentDocument
from .persistence.database import connect
from .retrieval.hybrid_search import HybridSearch
from .retrieval.index_persistence import (
    IndexGenerationStore,
    IndexPersistenceError,
    chunk_catalog_hash,
)
from .retrieval.search import SemanticSearch

SETTINGS = get_settings()
logging.basicConfig(level=SETTINGS.log_level)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = SETTINGS.data_dir
DOCUMENTS_DIR = DATA_DIR / "documents"
DATABASE_PATH = SETTINGS.resolved_database_path
EVALUATION_METRICS_PATH = DATA_DIR / "evaluation" / "metrics.json"
MAX_UPLOAD_BYTES = SETTINGS.max_upload_bytes
PDF_SIGNATURE = b"%PDF"
logger = logging.getLogger(__name__)

class HealthResponse(BaseModel):
    status: str
    service: str


class ReadyResponse(BaseModel):
    status: str
    service: str
    startup_complete: bool
    database_ready: bool
    retrieval_ready: bool
    generation_configured: bool
    generation_error_category: str | None = None


class RootResponse(BaseModel):
    name: str
    description: str


class QARequest(BaseModel):
    question: str = Field(min_length=1, max_length=SETTINGS.max_question_length)
    top_k: int = Field(default=5, ge=1, le=50)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    user_id: str
    email: str
    created_at: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class QASource(BaseModel):
    source_id: str
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str
    score: float | None = None
    semantic_rank: int | None = None
    bm25_rank: int | None = None
    semantic_score: float | None = None
    bm25_score: float | None = None


class QAResponse(BaseModel):
    answer: str
    citations: list[str]
    sources: list[QASource]


class DocumentUploadResponse(BaseModel):
    document_id: str
    filename: str
    status: str
    page_count: int
    chunk_count: int


class DocumentStatusResponse(BaseModel):
    document_id: str
    filename: str
    status: str
    page_count: int = 0
    chunk_count: int = 0
    error: str | None = None


class DocumentResponse(BaseModel):
    document_id: str
    filename: str
    status: str
    page_count: int
    chunk_count: int
    size_bytes: int
    created_at: str
    updated_at: str
    error: str | None = None


class IndexStatusResponse(BaseModel):
    ready: bool
    dense_status: str
    bm25_status: str
    active_generation_id: str | None = None
    persisted_chunk_count: int
    indexed_chunk_count: int
    operation_in_progress: bool
    error: str | None = None


class IndexRebuildResponse(BaseModel):
    status: str
    message: str
    generation_id: str | None = None
    indexed_chunk_count: int


class EvaluationMetricsResponse(BaseModel):
    available: bool
    message: str
    metrics: dict[str, float] = Field(default_factory=dict)


def _status_response(document: PersistentDocument) -> DocumentStatusResponse:
    return DocumentStatusResponse(
        document_id=document.document_id,
        filename=document.filename,
        status=document.status,
        page_count=document.page_count,
        chunk_count=document.chunk_count,
        error=document.error,
    )


def _document_response(document: PersistentDocument) -> DocumentResponse:
    return DocumentResponse(
        document_id=document.document_id,
        filename=document.filename,
        status=document.status,
        page_count=document.page_count,
        chunk_count=document.chunk_count,
        size_bytes=document.size_bytes,
        created_at=document.created_at,
        updated_at=document.updated_at,
        error=document.error,
    )


def _safe_document_path(document: PersistentDocument) -> Path:
    root = DATA_DIR.resolve()
    path = (DATA_DIR / document.stored_path).resolve()
    if root not in path.parents:
        raise ValueError("Stored document path is outside the data directory")
    return path


def _reset_and_index(chunks: list, retriever: HybridSearch) -> None:
    retriever.semantic_search.store._index = faiss.IndexFlatIP(
        retriever.semantic_search.store.dimension
    )
    retriever.semantic_search.store._chunks = []
    retriever.bm25_retriever._replace_chunks([])
    retriever.index_chunks(chunks)


def _rebuild_indexes_locked(repository: DocumentRepository) -> str | None:
    owner_id = getattr(app.state, "rebuild_owner_id", None)
    if owner_id is not None:
        return _rebuild_user_index_locked(owner_id)
    retriever = app.state.rag_pipeline.retriever
    if not isinstance(retriever, HybridSearch):
        raise IndexPersistenceError("Configured retriever does not support persistence")
    chunks = repository.all_active_chunks()
    if not chunks:
        active_manifest = repository.active_index_manifest()
        if active_manifest is not None:
            repository.mark_index_manifest_invalid(
                active_manifest.generation_id, "No active chunks"
            )
        _reset_and_index([], retriever)
        app.state.retrieval_ready = True
        return None
    _reset_and_index(chunks, retriever)
    IndexGenerationStore(DATA_DIR, repository).save_generation(retriever, chunks)
    app.state.retrieval_ready = True
    manifest = repository.active_index_manifest()
    return manifest.generation_id if manifest is not None else None


def _set_retrieval_failure(error: str) -> None:
    app.state.retrieval_ready = False
    app.state.retrieval_error = error


def _require_user(user_id: str):
    user = app.state.persistence.user_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    return user


def _user_retriever(user_id: str) -> HybridSearch:
    retrievers: dict[str, object] = app.state.user_retrievers
    retriever = retrievers.get(user_id)
    if retriever is None:
        base = app.state.rag_pipeline.retriever
        encoder = base.semantic_search.encoder if isinstance(base, HybridSearch) else None
        retriever = HybridSearch(
            semantic_search=SemanticSearch(encoder=encoder),
        )
        chunks = app.state.persistence.all_active_chunks_for_user(user_id)
        IndexGenerationStore(DATA_DIR, app.state.persistence, user_id).restore_or_rebuild(
            retriever, chunks
        )
        retrievers[user_id] = retriever
    elif not isinstance(retriever, HybridSearch):
        return retriever
    return retriever


def _user_lock(user_id: str) -> threading.RLock:
    locks: dict[str, threading.RLock] = app.state.user_operation_locks
    with app.state.user_operation_locks_guard:
        return locks.setdefault(user_id, threading.RLock())


def _rebuild_user_index_locked(user_id: str) -> str | None:
    base = app.state.rag_pipeline.retriever
    encoder = base.semantic_search.encoder if isinstance(base, HybridSearch) else None
    retriever = HybridSearch(semantic_search=SemanticSearch(encoder=encoder))
    chunks = app.state.persistence.all_active_chunks_for_user(user_id)
    if chunks:
        retriever.index_chunks(chunks)
    else:
        retriever.semantic_search._load_index(
            faiss.IndexFlatIP(retriever.semantic_search.store.dimension), []
        )
        retriever.bm25_retriever._replace_chunks([])
    store = IndexGenerationStore(DATA_DIR, app.state.persistence, user_id)
    if chunks:
        store.save_generation(retriever, chunks)
    else:
        manifest = app.state.persistence.active_index_manifest(user_id)
        if manifest is not None:
            app.state.persistence.mark_index_manifest_invalid(
                manifest.generation_id, "No active chunks", user_id
            )
    app.state.user_retrievers[user_id] = retriever
    users = app.state.persistence.list_users()
    base = app.state.rag_pipeline.retriever
    if isinstance(base, HybridSearch):
        if len(users) == 1:
            _restore_retriever(base, _retriever_snapshot(retriever))
        else:
            _reset_and_index([], base)
    return (
        app.state.persistence.active_index_manifest(user_id).generation_id
        if app.state.persistence.active_index_manifest(user_id) is not None
        else None
    )


def _generation_status() -> tuple[bool, str | None]:
    generator = getattr(app.state.rag_pipeline, "llm_client", None)
    settings = getattr(generator, "settings", None)
    configured = bool(
        getattr(settings, "google_api_key", None)
        and getattr(settings, "google_genai_model", None)
    )
    category = getattr(generator, "last_error_category", None)
    return configured, category


def _database_is_ready() -> bool:
    repository: DocumentRepository = app.state.persistence
    repository.initialize()
    with connect(repository.database_path) as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    return {"documents", "chunks", "index_manifests", "app_metadata"} <= tables


def _active_generation_is_valid(
    repository: DocumentRepository,
    retriever: object,
    chunks: list,
    owner_id: str | None = None,
) -> bool:
    if not chunks:
        return True
    if not isinstance(retriever, HybridSearch):
        return False
    manifest = repository.active_index_manifest(owner_id)
    if manifest is None:
        return False
    try:
        directory = (DATA_DIR / manifest.directory).resolve()
        if DATA_DIR.resolve() not in directory.parents:
            return False
        data = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        expected_ids = [chunk.chunk_id for chunk in chunks]
        if (
            data.get("generation_id") != manifest.generation_id
            or data.get("chunk_ids") != expected_ids
            or data.get("chunk_catalog_hash") != chunk_catalog_hash(chunks)
            or data.get("vector_count") != len(chunks)
            or data.get("embedding_dimension")
            != retriever.semantic_search.store.dimension
        ):
            return False
        index = faiss.read_index(str(directory / "faiss.index"))
        if index.ntotal != len(chunks) or index.d != retriever.semantic_search.store.dimension:
            return False
        dense_ids = [chunk.chunk_id for chunk in retriever.semantic_search.store._chunks]
        bm25_ids = [chunk.chunk_id for chunk in retriever.bm25_retriever._chunks]
        return dense_ids == expected_ids and bm25_ids == expected_ids
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error, json.JSONDecodeError):
        return False


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _retriever_snapshot(retriever: object):
    if hasattr(retriever, "semantic_search") and hasattr(retriever, "bm25_retriever"):
        semantic = retriever.semantic_search
        bm25 = retriever.bm25_retriever
        return semantic._snapshot(), bm25._snapshot()
    return None


def _restore_retriever(retriever: object, snapshot) -> None:
    if snapshot is None:
        return
    retriever.semantic_search._restore(snapshot[0])
    retriever.bm25_retriever._restore(snapshot[1])


def _cleanup_upload_files(staging: Path, destination: Path) -> None:
    if staging.exists():
        staging.unlink()
    if destination.exists():
        destination.unlink()
    try:
        staging.parent.rmdir()
    except OSError:
        pass


def _recover_persisted_documents() -> None:
    with app.state.index_operation_lock:
        _recover_persisted_documents_locked()


def _recover_persisted_documents_locked() -> None:
    repository: DocumentRepository = app.state.persistence
    repository.initialize()
    statuses: dict[str, DocumentStatusResponse] = {}
    retriever = app.state.rag_pipeline.retriever
    processing_documents: list[str] = []
    for document in repository.list_all():
        if document.status in {"failed", "deleted"}:
            continue
        path = DATA_DIR / document.stored_path
        if not path.exists():
            repository.mark_failed(document.document_id, "Stored PDF is missing")
            continue
        try:
            content = path.read_bytes()
            if len(content) != document.size_bytes or _sha256(content) != document.sha256:
                raise ValueError("Stored PDF failed integrity validation")
            chunks = repository.chunks_for_document(document.document_id)
            if not chunks:
                pages = [
                    replace(page, filename=document.filename)
                    for page in load_pdf(path, document_id=document.document_id)
                ]
                chunks = chunk_pages(pages)
                if not chunks:
                    raise ValueError("The PDF did not contain extractable text")
                repository.store_chunks(
                    document.document_id,
                    chunks,
                    page_count=len(pages),
                )
            if document.status == "processing":
                processing_documents.append(document.document_id)
        except (OSError, ValueError, RuntimeError):
            repository.mark_failed(document.document_id, "Document recovery failed")
    try:
        if not isinstance(retriever, HybridSearch):
            raise IndexPersistenceError("Configured retriever does not support persistence")
        app.state.user_retrievers = {}
        users = repository.list_users()
        for user in users:
            user_retriever = HybridSearch(
                semantic_search=SemanticSearch(encoder=retriever.semantic_search.encoder),
            )
            IndexGenerationStore(DATA_DIR, repository, user.user_id).restore_or_rebuild(
                user_retriever, repository.all_active_chunks_for_user(user.user_id)
            )
            app.state.user_retrievers[user.user_id] = user_retriever
        if len(users) == 1:
            _restore_retriever(retriever, _retriever_snapshot(app.state.user_retrievers[users[0].user_id]))
        else:
            _reset_and_index([], retriever)
        for document_id in processing_documents:
            repository.mark_processed(document_id)
    except (IndexPersistenceError, OSError, ValueError, RuntimeError):
        logger.exception("Persistent retrieval recovery failed")
        app.state.retrieval_ready = False
        app.state.document_status = statuses
        return
    for document in repository.list_all():
        if document.status == "processed":
            statuses[document.document_id] = _status_response(document)
    app.state.retrieval_ready = True
    app.state.retrieval_error = None
    app.state.document_status = statuses


@asynccontextmanager
async def lifespan(_: FastAPI):
    app.state.startup_complete = False
    app.state.database_ready = False
    app.state.index_operation_in_progress = True
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
        app.state.persistence.initialize()
        app.state.database_ready = True
        _recover_persisted_documents()
    except Exception:
        logger.exception("Application startup recovery failed")
        app.state.startup_error = "Startup initialization failed"
        app.state.retrieval_ready = False
    finally:
        app.state.startup_complete = True
        app.state.index_operation_in_progress = False
    yield


app = FastAPI(
    title="RAGScope",
    description=(
        "An intelligent document question-answering system with "
        "configurable retrieval and hallucination evaluation."
    ),
    lifespan=lifespan,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if SETTINGS.app_env == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=SETTINGS.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.state.rag_pipeline = RAGPipeline(retriever=HybridSearch())
app.state.persistence = DocumentRepository(DATABASE_PATH)
app.state.document_status: dict[str, DocumentStatusResponse] = {}
app.state.retrieval_ready = True
app.state.retrieval_error: str | None = None
app.state.startup_complete = True
app.state.database_ready = True
app.state.startup_error: str | None = None
app.state.index_operation_in_progress = False
app.state.index_operation_lock = threading.RLock()
app.state.user_retrievers: dict[str, object] = {}
app.state.user_operation_locks: dict[str, threading.RLock] = {}
app.state.user_operation_locks_guard = threading.RLock()
app.state.auth_rate_limiter = InMemoryRateLimiter(
    SETTINGS.auth_rate_limit,
    SETTINGS.auth_rate_window_seconds,
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=SETTINGS.port,
        reload=SETTINGS.app_env == "development",
    )


@app.get("/", response_model=RootResponse)
def read_root() -> RootResponse:
    return RootResponse(
        name="RAGScope",
        description=(
            "An intelligent document question-answering system with "
            "configurable retrieval and hallucination evaluation."
        ),
    )


@app.post("/api/auth/register", response_model=UserResponse, status_code=201)
def register(request: RegisterRequest, http_request: Request) -> UserResponse:
    if not app.state.auth_rate_limiter.allow(f"register:{http_request.client.host if http_request.client else 'unknown'}"):
        logger.warning("security_event=auth_rate_limit event=register")
        raise HTTPException(status_code=429, detail="Too many authentication attempts")
    try:
        email = normalize_email(request.email)
        validate_password(request.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user_id = str(uuid4())
    try:
        user = app.state.persistence.create_user(user_id, email, password_hash.hash(request.password))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="An account with these credentials already exists") from None
    return UserResponse(user_id=user.user_id, email=user.email, created_at=user.created_at)


@app.post("/api/auth/login", response_model=LoginResponse)
def login(request: RegisterRequest, http_request: Request) -> LoginResponse:
    if not app.state.auth_rate_limiter.allow(f"login:{http_request.client.host if http_request.client else 'unknown'}"):
        logger.warning("security_event=auth_rate_limit event=login")
        raise HTTPException(status_code=429, detail="Too many authentication attempts")
    try:
        email = normalize_email(request.email)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid email or password") from None
    user = app.state.persistence.user_by_email(email)
    if user is None or not user.is_active or not password_hash.verify(request.password, user.password_hash):
        logger.warning("security_event=auth_failure event=login")
        raise HTTPException(status_code=401, detail="Invalid email or password")
    logger.info("security_event=auth_success event=login user_id=%s", user.user_id)
    try:
        access_token = create_access_token(user.user_id)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication service is not configured",
        ) from exc
    return LoginResponse(
        access_token=access_token,
        user=UserResponse(user_id=user.user_id, email=user.email, created_at=user.created_at),
    )


@app.get("/api/auth/me", response_model=UserResponse)
def me(user_id: str = Depends(current_user)) -> UserResponse:
    user = _require_user(user_id)
    return UserResponse(user_id=user.user_id, email=user.email, created_at=user.created_at)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Lightweight process liveness probe; performs no dependency checks."""
    return HealthResponse(status="ok", service="RAGScope")


@app.get("/ready", response_model=ReadyResponse)
def ready() -> ReadyResponse:
    """Report startup and database readiness without contacting external providers."""
    try:
        database_ready = _database_is_ready()
    except (OSError, RuntimeError, ValueError, sqlite3.Error):
        database_ready = False
    startup_complete = bool(getattr(app.state, "startup_complete", False))
    generation_configured, generation_error_category = _generation_status()
    response = ReadyResponse(
        status="ready" if startup_complete and database_ready else "unavailable",
        service="RAGScope",
        startup_complete=startup_complete,
        database_ready=database_ready,
        retrieval_ready=bool(getattr(app.state, "retrieval_ready", False)),
        generation_configured=generation_configured,
        generation_error_category=generation_error_category,
    )
    if response.status != "ready":
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=503, content=response.model_dump())
    return response


@app.post("/documents/upload", response_model=DocumentUploadResponse)
async def upload_document(file: UploadFile, user_id: str = Depends(current_user)) -> DocumentUploadResponse:
    with _user_lock(user_id):
        _require_user(user_id)
        return await _upload_document_locked(file, user_id)

async def _upload_document_locked(file: UploadFile, owner_id: str) -> DocumentUploadResponse:
    filename = Path(file.filename or "").name
    if not filename or Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=422, detail="Only PDF uploads are supported")
    document_id = f"{Path(filename).stem}-{uuid4().hex[:8]}"
    destination = DOCUMENTS_DIR / f"{document_id}.pdf"
    staging = DOCUMENTS_DIR / ".staging" / f"{document_id}.pdf"
    destination.parent.mkdir(parents=True, exist_ok=True)
    status = DocumentStatusResponse(
        document_id=document_id,
        filename=filename,
        status="processing",
    )
    repository: DocumentRepository = app.state.persistence
    repository.initialize()
    try:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"PDF upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit",
            )
        if not content.startswith(PDF_SIGNATURE):
            raise HTTPException(status_code=422, detail="Uploaded file is not a valid PDF")
        repository.create_processing(
            document_id=document_id,
            filename=filename,
            stored_path=str(destination.relative_to(DATA_DIR)),
            size_bytes=len(content),
            sha256=_sha256(content),
            owner_id=owner_id,
        )
        staging.parent.mkdir(parents=True, exist_ok=True)
        staging.write_bytes(content)
        os.replace(staging, destination)
        pages = [
            replace(page, filename=filename)
            for page in load_pdf(destination, document_id=document_id)
        ]
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError("The PDF did not contain extractable text")
        repository.store_chunks(document_id, chunks, page_count=len(pages))
        compatibility_retriever = app.state.rag_pipeline.retriever
        if not isinstance(compatibility_retriever, HybridSearch):
            compatibility_retriever.index_chunks(chunks)
        repository.mark_processed(document_id)
        _rebuild_user_index_locked(owner_id)
        persisted = repository.get(document_id)
        if persisted is None:
            raise RuntimeError("Document persistence failed")
        status = _status_response(persisted)
        app.state.document_status[document_id] = status
        logger.info(
            "security_event=document_upload user_id=%s document_id=%s size_bytes=%s",
            owner_id,
            document_id,
            len(content),
        )
        return DocumentUploadResponse(**status.model_dump())
    except HTTPException:
        if repository.get(document_id) is not None:
            repository.mark_failed(document_id, "Document processing failed")
        app.state.document_status.pop(document_id, None)
        _cleanup_upload_files(staging, destination)
        raise
    except Exception as exc:
        if repository.get(document_id) is not None:
            repository.mark_failed(document_id, "Document processing failed")
        app.state.document_status.pop(document_id, None)
        _cleanup_upload_files(staging, destination)
        raise HTTPException(status_code=422, detail="Document processing failed") from exc


@app.get("/documents", response_model=list[DocumentResponse])
def list_documents(user_id: str = Depends(current_user)) -> list[DocumentResponse]:
    repository: DocumentRepository = app.state.persistence
    _require_user(user_id)
    return [_document_response(document) for document in repository.list_all_for_user(user_id, newest_first=True)]


@app.get("/documents/{document_id}", response_model=DocumentResponse)
def document_details(document_id: str, user_id: str = Depends(current_user)) -> DocumentResponse:
    repository: DocumentRepository = app.state.persistence
    document = repository.get(document_id)
    if document is None or document.owner_id != user_id:
        logger.warning(
            "security_event=unauthorized_resource_access user_id=%s resource=document document_id=%s",
            user_id,
            document_id,
        )
        raise HTTPException(status_code=404, detail="Document not found")
    return _document_response(document)


@app.get("/documents/{document_id}/status", response_model=DocumentStatusResponse)
def document_status(document_id: str, user_id: str = Depends(current_user)) -> DocumentStatusResponse:
    repository: DocumentRepository = app.state.persistence
    document = repository.get(document_id)
    if document is None or document.owner_id != user_id:
        logger.warning(
            "security_event=unauthorized_resource_access user_id=%s resource=document_status document_id=%s",
            user_id,
            document_id,
        )
        raise HTTPException(status_code=404, detail="Document not found")
    return _status_response(document)


@app.delete("/documents/{document_id}")
def delete_document(document_id: str, user_id: str = Depends(current_user)) -> dict[str, str]:
    with _user_lock(user_id):
        repository: DocumentRepository = app.state.persistence
        document = repository.get(document_id)
        if document is None or document.owner_id != user_id:
            logger.warning(
                "security_event=unauthorized_resource_access user_id=%s resource=document_delete document_id=%s",
                user_id,
                document_id,
            )
            raise HTTPException(status_code=404, detail="Document not found")
        try:
            removed = repository.delete_document(document_id)
            if removed is None:
                raise HTTPException(status_code=404, detail="Document not found")
            app.state.rebuild_owner_id = user_id
            generation_id = _rebuild_indexes_locked(repository)
            app.state.rebuild_owner_id = None
            path = _safe_document_path(removed)
            if path.exists():
                path.unlink()
            app.state.document_status.pop(document_id, None)
            app.state.user_retrievers.pop(user_id, None)
            app.state.retrieval_error = None
            logger.info(
                "security_event=document_delete user_id=%s document_id=%s",
                user_id,
                document_id,
            )
            return {
                "status": "deleted",
                "document_id": document_id,
                "generation_id": generation_id or "",
            }
        except HTTPException:
            raise
        except Exception as exc:
            app.state.rebuild_owner_id = None
            _set_retrieval_failure("Document deletion recovery failed")
            logger.exception("Document deletion recovery failed: category=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Document deletion could not be completed") from exc


@app.post("/indexes/rebuild", response_model=IndexRebuildResponse)
def rebuild_indexes(user_id: str = Depends(current_user)) -> IndexRebuildResponse:
    with _user_lock(user_id):
        _require_user(user_id)
        app.state.index_operation_in_progress = True
        try:
            generation_id = _rebuild_user_index_locked(user_id)
            retriever = _user_retriever(user_id)
            count = len(retriever.semantic_search.store)
            logger.info(
                "security_event=index_rebuild user_id=%s generation_id=%s indexed_chunk_count=%s",
                user_id,
                generation_id or "",
                count,
            )
            return IndexRebuildResponse(
                status="ready",
                message="Retrieval indexes rebuilt successfully.",
                generation_id=generation_id,
                indexed_chunk_count=count,
            )
        except Exception as exc:
            _set_retrieval_failure("Index rebuild failed")
            logger.exception("Index rebuild failed: category=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Index rebuild failed") from exc
        finally:
            app.state.index_operation_in_progress = False


@app.get("/indexes/status", response_model=IndexStatusResponse)
def index_status(user_id: str = Depends(current_user)) -> IndexStatusResponse:
    """Report whether dense and keyword indexes share a valid active generation."""
    repository: DocumentRepository = app.state.persistence
    try:
        _require_user(user_id)
        persisted_chunks = repository.all_active_chunks_for_user(user_id)
        manifest = repository.active_index_manifest(user_id)
    except (OSError, RuntimeError, ValueError, sqlite3.Error):
        raise HTTPException(status_code=503, detail="Retrieval status is unavailable") from None
    with _user_lock(user_id):
        retriever = _user_retriever(user_id)
    persisted_count = len(persisted_chunks)
    indexed_count = 0
    if isinstance(retriever, HybridSearch):
        indexed_count = len(retriever.semantic_search.store)
        bm25_count = len(retriever.bm25_retriever)
    else:
        bm25_count = 0
    manifest_matches_scope = (
        manifest is not None
        and chunk_catalog_hash(persisted_chunks) == manifest.chunk_catalog_hash
    )
    generation_valid = (
        _active_generation_is_valid(
            repository,
            retriever,
            persisted_chunks,
            user_id,
        )
        if manifest_matches_scope
        else True
    )
    consistent = (
        app.state.retrieval_ready
        and indexed_count == persisted_count
        and bm25_count == persisted_count
        and generation_valid
    )
    base_retriever = app.state.rag_pipeline.retriever
    if consistent and len(repository.list_users()) == 1 and isinstance(base_retriever, HybridSearch):
        consistent = (
            len(base_retriever.semantic_search.store) == persisted_count
            and len(base_retriever.bm25_retriever) == persisted_count
        )
    operation_in_progress = app.state.index_operation_in_progress
    status_error = (
        "Index operation in progress"
        if operation_in_progress
        else getattr(app.state, "retrieval_error", None)
    )
    return IndexStatusResponse(
        ready=consistent,
        dense_status="rebuilding" if operation_in_progress else ("ready" if consistent else "unavailable"),
        bm25_status="rebuilding" if operation_in_progress else ("ready" if consistent else "unavailable"),
        active_generation_id=manifest.generation_id if manifest_matches_scope and consistent else None,
        persisted_chunk_count=persisted_count,
        indexed_chunk_count=indexed_count,
        operation_in_progress=operation_in_progress,
        error=None if consistent else status_error,
    )


@app.get("/evaluation/metrics", response_model=EvaluationMetricsResponse)
def evaluation_metrics(user_id: str = Depends(current_user)) -> EvaluationMetricsResponse:
    _require_user(user_id)
    if not EVALUATION_METRICS_PATH.exists():
        return EvaluationMetricsResponse(
            available=False,
            message="No evaluation metrics are available yet.",
        )
    try:
        payload = json.loads(EVALUATION_METRICS_PATH.read_text(encoding="utf-8"))
        metrics = payload.get("metrics", payload)
        if not isinstance(metrics, dict) or not all(
            isinstance(value, (int, float)) for value in metrics.values()
        ):
            raise ValueError
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Evaluation metrics could not be read") from exc
    return EvaluationMetricsResponse(
        available=True,
        message="Evaluation metrics loaded from the saved report.",
        metrics={key: float(value) for key, value in metrics.items()},
    )


@app.post("/qa", response_model=QAResponse)
def answer_question(request: QARequest, user_id: str = Depends(current_user)) -> QAResponse:
    if not request.question.strip():
        raise HTTPException(status_code=422, detail="question must be a non-empty string")
    request_id = uuid4().hex
    request_started = time.perf_counter()
    timing: dict[str, float] = {}
    logger.info("QA_TIMING request_id=%s event=received", request_id)
    lock_started = time.perf_counter()
    try:
        with _user_lock(user_id):
            timing["lock_wait_ms"] = (time.perf_counter() - lock_started) * 1000
            if not getattr(app.state, "retrieval_ready", True):
                raise HTTPException(status_code=503, detail="Retrieval is unavailable")
            _require_user(user_id)
            pipeline = RAGPipeline(retriever=_user_retriever(user_id), llm_client=app.state.rag_pipeline.llm_client)
            result = pipeline.answer(
                request.question,
                top_k=request.top_k,
                timing=timing,
            )
    except NoEvidenceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RetrievalError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMClientError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except InvalidCitationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        total_ms = (time.perf_counter() - request_started) * 1000
        fields = {
            "lock_wait_ms": timing.get("lock_wait_ms", 0.0),
            "embedding_ms": timing.get("embedding_ms", 0.0),
            "faiss_ms": timing.get("faiss_ms", 0.0),
            "bm25_ms": timing.get("bm25_ms", 0.0),
            "fusion_ms": timing.get("fusion_ms", 0.0),
            "context_ms": timing.get("context_ms", 0.0),
            "generation_ms": timing.get("generation_ms", 0.0),
            "citation_ms": timing.get("citation_ms", 0.0),
            "total_ms": total_ms,
        }
        logger.info(
            "QA_TIMING request_id=%s %s",
            request_id,
            " ".join(f"{key}={value:.3f}" for key, value in fields.items()),
        )
    return QAResponse(
        answer=result.answer,
        citations=list(result.citations),
        sources=[
            QASource.model_validate(source, from_attributes=True)
            for source in result.sources
        ],
    )
