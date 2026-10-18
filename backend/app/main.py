from fastapi import FastAPI
from pydantic import BaseModel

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
