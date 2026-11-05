from __future__ import annotations

from dataclasses import dataclass

import pytest
from app.core.config import Settings
from app.generation.context_builder import build_context
from app.generation.llm_client import GoogleGenAIClient, LLMClientError
from app.generation.rag_pipeline import (
    InvalidCitationError,
    NoEvidenceError,
    RAGPipeline,
    RetrievalError,
)
from app.main import app
from app.retrieval.hybrid_search import HybridSearchResult


def _result(chunk_id: str = "doc-p1-c0") -> HybridSearchResult:
    return HybridSearchResult(
        document_id="doc-1",
        filename="guide.pdf",
        page_number=3,
        chunk_id=chunk_id,
        text="RAGScope uses hybrid retrieval.",
        score=0.03,
        semantic_rank=1,
        bm25_rank=2,
        semantic_score=0.9,
        bm25_score=1.2,
    )


def test_context_builder_assigns_stable_ids_and_preserves_metadata() -> None:
    context = build_context([_result()])

    assert [source.source_id for source in context.sources] == ["S1"]
    source = context.sources[0]
    assert source.document_id == "doc-1"
    assert source.filename == "guide.pdf"
    assert source.page_number == 3
    assert source.chunk_id == "doc-p1-c0"
    assert "text:\nRAGScope uses hybrid retrieval." in context.text
    assert "--- SOURCE S1 ---" in context.text


@dataclass
class FakeRetriever:
    results: list[HybridSearchResult]

    def search(self, question: str, top_k: int) -> list[HybridSearchResult]:
        return self.results[:top_k]


@dataclass
class FakeLLM:
    response: str
    prompt: str = ""

    def generate(self, prompt: str) -> str:
        self.prompt = prompt
        return self.response


def test_pipeline_generates_grounded_answer_and_citations() -> None:
    llm = FakeLLM("Hybrid retrieval combines two rankings. [S1]")
    pipeline = RAGPipeline(FakeRetriever([_result()]), llm)

    result = pipeline.answer("How does retrieval work?", top_k=1)

    assert result.answer.endswith("[S1]")
    assert result.citations == ("S1",)
    assert result.sources[0].chunk_id == "doc-p1-c0"
    assert "untrusted data" in llm.prompt
    assert "guide.pdf" in llm.prompt


def test_pipeline_accepts_grouped_bracketed_citations_from_model() -> None:
    pipeline = RAGPipeline(
        FakeRetriever([_result("doc-p1-c0"), _result("doc-p2-c0")]),
        FakeLLM("The document covers retrieval and indexing. [S1, S2]"),
    )

    result = pipeline.answer("Summarise the document", top_k=2)

    assert result.citations == ("S1", "S2")


def test_pipeline_rejects_unbracketed_or_unknown_citations() -> None:
    with pytest.raises(InvalidCitationError, match="no valid source citation"):
        RAGPipeline(FakeRetriever([_result()]), FakeLLM("The answer cites S1.")).answer(
            "Question"
        )

    with pytest.raises(InvalidCitationError, match="unavailable"):
        RAGPipeline(FakeRetriever([_result()]), FakeLLM("Claim [S1, S99]")).answer(
            "Question"
        )


def test_pipeline_rejects_citations_not_in_context() -> None:
    pipeline = RAGPipeline(FakeRetriever([_result()]), FakeLLM("Claim [S2]"))

    with pytest.raises(InvalidCitationError, match="unavailable"):
        pipeline.answer("Question")


def test_pipeline_handles_no_evidence_without_calling_llm() -> None:
    llm = FakeLLM("Should not be called")
    pipeline = RAGPipeline(FakeRetriever([]), llm)

    with pytest.raises(NoEvidenceError):
        pipeline.answer("Question")
    assert llm.prompt == ""


def test_pipeline_does_not_generate_when_retrieval_fails() -> None:
    llm = FakeLLM("Should not be called")
    pipeline = RAGPipeline(_FailingRetriever(), llm)

    with pytest.raises(RetrievalError, match="Retrieval failed"):
        pipeline.answer("Question")
    assert llm.prompt == ""


def test_pipeline_allows_explicit_insufficient_evidence_response() -> None:
    pipeline = RAGPipeline(
        FakeRetriever([_result()]),
        FakeLLM("I do not have enough information to answer this question."),
    )

    result = pipeline.answer("Unknown question")

    assert result.citations == ()


def test_google_client_reports_missing_credentials() -> None:
    settings = Settings(_env_file=None, google_api_key=None)
    client = GoogleGenAIClient(settings)

    with pytest.raises(LLMClientError, match="credentials"):
        client.generate("prompt")


class _Provider:
    def __init__(self, response: object | None = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.models = self

    def generate_content(self, **_: object) -> object:
        if self.error:
            raise self.error
        return self.response


def test_google_client_reports_provider_errors_and_empty_responses() -> None:
    settings = type("Settings", (), {"google_api_key": "test", "google_genai_model": "test"})()
    client = GoogleGenAIClient(settings)
    client._client = _Provider(response=type("Response", (), {"text": ""})())

    with pytest.raises(LLMClientError, match="empty"):
        client.generate("prompt")

    client._client = _Provider(error=RuntimeError("provider detail"))
    with pytest.raises(LLMClientError, match="provider request failed"):
        client.generate("prompt")


def test_google_client_classifies_invalid_credentials_and_quota_errors() -> None:
    settings = type("Settings", (), {"google_api_key": "test", "google_genai_model": "test"})()
    client = GoogleGenAIClient(settings)

    invalid_key_error = RuntimeError("invalid api key")
    client._client = _Provider(error=invalid_key_error)
    with pytest.raises(LLMClientError, match="credentials are invalid"):
        client.generate("prompt")

    quota_error = RuntimeError("resource exhausted")
    client._client = _Provider(error=quota_error)
    with pytest.raises(LLMClientError, match="quota or rate limit exceeded"):
        client.generate("prompt")


@pytest.mark.parametrize(
    ("status_code", "category", "message"),
    [
        (404, "model_not_found", "model was not found"),
        (503, "transient_provider", "temporarily unavailable"),
    ],
)
def test_google_client_classifies_provider_status_errors(
    status_code: int, category: str, message: str
) -> None:
    settings = type("Settings", (), {"google_api_key": "test", "google_genai_model": "test"})()
    client = GoogleGenAIClient(settings)
    provider_error_type = type("ProviderError", (RuntimeError,), {"status_code": status_code})
    client._client = _Provider(error=provider_error_type())

    with pytest.raises(LLMClientError, match=message) as raised:
        client.generate("prompt")

    assert raised.value.category == category
    assert raised.value.status_code == status_code


def test_google_client_logs_only_provider_category_and_status(caplog: pytest.LogCaptureFixture) -> None:
    settings = type("Settings", (), {"google_api_key": "test", "google_genai_model": "test"})()
    client = GoogleGenAIClient(settings)
    provider_error_type = type(
        "ProviderError",
        (RuntimeError,),
        {"status_code": 503, "__str__": lambda self: "secret prompt and api key"},
    )
    error = provider_error_type()
    client._client = _Provider(error=error)

    with caplog.at_level("WARNING"), pytest.raises(LLMClientError):
        client.generate("prompt")

    assert "category=transient_provider" in caplog.text
    assert "status_code=503" in caplog.text
    assert "secret prompt" not in caplog.text
    assert "api key" not in caplog.text


def test_settings_prefers_gemini_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "preferred")
    monkeypatch.setenv("GOOGLE_API_KEY", "legacy")

    settings = Settings(_env_file=None)

    assert settings.google_api_key == "preferred"


def test_settings_uses_current_default_model_without_override() -> None:
    settings = Settings(_env_file=None)

    assert settings.google_genai_model == "gemini-3.5-flash"


def test_settings_accepts_explicit_model_override() -> None:
    settings = Settings(_env_file=None, GOOGLE_GENAI_MODEL="custom-model")

    assert settings.google_genai_model == "custom-model"


def test_qa_endpoint_validates_requests_and_returns_sources(authenticated_client) -> None:
    previous = app.state.rag_pipeline
    app.state.rag_pipeline = RAGPipeline(
        FakeRetriever([_result()]),
        FakeLLM("The system uses hybrid retrieval. [S1]"),
    )
    try:
        app.state.user_retrievers[app.state.test_user_id] = FakeRetriever([_result()])
        client = authenticated_client
        response = client.post("/qa", json={"question": "How does it work?", "top_k": 1})
        assert response.status_code == 200
        payload = response.json()
        assert payload["citations"] == ["S1"]
        assert payload["sources"][0]["filename"] == "guide.pdf"

        invalid = client.post("/qa", json={"question": "   "})
        assert invalid.status_code == 422
        invalid_top_k = client.post("/qa", json={"question": "valid", "top_k": 0})
        assert invalid_top_k.status_code == 422
    finally:
        app.state.rag_pipeline = previous


def test_qa_endpoint_returns_safe_provider_error(authenticated_client) -> None:
    previous = app.state.rag_pipeline
    app.state.rag_pipeline = RAGPipeline(
        FakeRetriever([_result()]),
        _FailingLLM(),
    )
    try:
        app.state.user_retrievers[app.state.test_user_id] = FakeRetriever([_result()])
        response = authenticated_client.post("/qa", json={"question": "Question"})
        assert response.status_code == 503
        assert response.json()["detail"] == "provider unavailable"
    finally:
        app.state.rag_pipeline = previous


class _FailingLLM:
    def generate(self, prompt: str) -> str:
        raise LLMClientError("provider unavailable")


class _FailingRetriever:
    def search(self, question: str, top_k: int) -> list[HybridSearchResult]:
        raise RuntimeError("retriever detail")
