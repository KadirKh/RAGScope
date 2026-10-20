from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.generation.llm_client import LLMClientError
from app.generation.rag_pipeline import (
    InvalidCitationError,
    NoEvidenceError,
    RAGAnswer,
    RAGPipeline,
    RetrievalError,
)
from app.retrieval.hybrid_search import HybridSearch

app = FastAPI(
    title="RAGScope",
    description=(
        "An intelligent document question-answering system with "
        "configurable retrieval and hallucination evaluation."
    ),
)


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


app.state.rag_pipeline = RAGPipeline(retriever=HybridSearch())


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
