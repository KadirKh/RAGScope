import hashlib
import json
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .generation.llm_client import LLMClientError
from .generation.rag_pipeline import (
    InvalidCitationError,
    NoEvidenceError,
    RAGAnswer,
    RAGPipeline,
    RetrievalError,
)
from .ingestion.chunker import chunk_pages
from .ingestion.pdf_loader import load_pdf
from .persistence import DocumentRepository, PersistentDocument
from .retrieval.hybrid_search import HybridSearch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DOCUMENTS_DIR = PROJECT_ROOT / "data" / "documents"
DATABASE_PATH = DATA_DIR / "ragscope.sqlite3"
EVALUATION_METRICS_PATH = PROJECT_ROOT / "data" / "evaluation" / "metrics.json"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
PDF_SIGNATURE = b"%PDF"

class HealthResponse(BaseModel):
    status: str
    service: str


class RootResponse(BaseModel):
    name: str
    description: str


class QARequest(BaseModel):
    question: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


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
    repository: DocumentRepository = app.state.persistence
    repository.initialize()
    statuses: dict[str, DocumentStatusResponse] = {}
    retriever = app.state.rag_pipeline.retriever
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
            retriever.index_chunks(chunks)
            if document.status != "processed":
                repository.mark_processed(document.document_id)
            refreshed = repository.get(document.document_id)
            if refreshed is not None:
                statuses[document.document_id] = _status_response(refreshed)
        except (OSError, ValueError, RuntimeError):
            repository.mark_failed(document.document_id, "Document recovery failed")
    app.state.document_status = statuses


@asynccontextmanager
async def lifespan(_: FastAPI):
    _recover_persisted_documents()
    yield


app = FastAPI(
    title="RAGScope",
    description=(
        "An intelligent document question-answering system with "
        "configurable retrieval and hallucination evaluation."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.state.rag_pipeline = RAGPipeline(retriever=HybridSearch())
app.state.persistence = DocumentRepository(DATABASE_PATH)
app.state.document_status: dict[str, DocumentStatusResponse] = {}


@app.get("/", response_model=RootResponse)
def read_root() -> RootResponse:
    return RootResponse(
        name="RAGScope",
        description=(
            "An intelligent document question-answering system with "
            "configurable retrieval and hallucination evaluation."
        ),
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="RAGScope")


@app.post("/documents/upload", response_model=DocumentUploadResponse)
async def upload_document(file: UploadFile) -> DocumentUploadResponse:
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
        retriever = app.state.rag_pipeline.retriever
        snapshot = _retriever_snapshot(retriever)
        try:
            retriever.index_chunks(chunks)
            repository.mark_processed(document_id)
        except Exception:
            _restore_retriever(retriever, snapshot)
            raise
        persisted = repository.get(document_id)
        if persisted is None:
            raise RuntimeError("Document persistence failed")
        status = _status_response(persisted)
        app.state.document_status[document_id] = status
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


@app.get("/documents/{document_id}/status", response_model=DocumentStatusResponse)
def document_status(document_id: str) -> DocumentStatusResponse:
    repository: DocumentRepository = app.state.persistence
    document = repository.get(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return _status_response(document)


@app.get("/evaluation/metrics", response_model=EvaluationMetricsResponse)
def evaluation_metrics() -> EvaluationMetricsResponse:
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
def answer_question(request: QARequest) -> QAResponse:
    if not request.question.strip():
        raise HTTPException(status_code=422, detail="question must be a non-empty string")
    pipeline: RAGPipeline = app.state.rag_pipeline
    try:
        result: RAGAnswer = pipeline.answer(request.question, top_k=request.top_k)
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
    return QAResponse(
        answer=result.answer,
        citations=list(result.citations),
        sources=[
            QASource.model_validate(source, from_attributes=True)
            for source in result.sources
        ],
    )
