from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from ..core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class LLMClientError(RuntimeError):
    """A safe, user-facing generation failure without provider details."""

    def __init__(
        self,
        message: str,
        *,
        category: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.status_code = status_code


class AnswerGenerator(Protocol):
    def generate(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class _ProviderErrorDetails:
    category: str
    status_code: int | None
    message: str


class GoogleGenAIClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = None
        self.last_error_category: str | None = None

    def _get_client(self):
        if not self.settings.google_api_key:
            self.last_error_category = "credentials_not_configured"
            raise LLMClientError("Google GenAI credentials are not configured")
        if self._client is None:
            try:
                from google import genai

                self._client = genai.Client(api_key=self.settings.google_api_key)
            except Exception as exc:
                self.last_error_category = "client_initialization"
                logger.warning(
                    "Google GenAI client initialization failed: category=client_initialization"
                )
                raise LLMClientError("Could not initialize the Google GenAI client") from exc
        return self._client

    def generate(self, prompt: str) -> str:
        if not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        client = self._get_client()
        try:
            response = client.models.generate_content(
                model=self.settings.google_genai_model,
                contents=prompt,
            )
            text = getattr(response, "text", None)
        except Exception as exc:
            details = self._provider_error_details(exc)
            self.last_error_category = details.category
            logger.warning(
                "Google GenAI provider request failed: category=%s status_code=%s",
                details.category,
                details.status_code if details.status_code is not None else "unknown",
            )
            raise LLMClientError(
                details.message,
                category=details.category,
                status_code=details.status_code,
            ) from exc
        if not isinstance(text, str) or not text.strip():
            self.last_error_category = "empty_response"
            raise LLMClientError("The Google GenAI provider returned an empty response")
        return text.strip()

    @staticmethod
    def _provider_error_details(error: Exception) -> _ProviderErrorDetails:
        status_code = GoogleGenAIClient._status_code(error)
        details = str(error).lower()
        if status_code in (401, 403) or any(
            marker in details
            for marker in ("invalid api key", "unauthorized", "permission denied")
        ):
            return _ProviderErrorDetails(
                "authentication",
                status_code,
                "Google GenAI credentials are invalid",
            )
        if status_code == 404 or any(
            marker in details
            for marker in ("model not found", "not_found", "unknown model")
        ):
            return _ProviderErrorDetails(
                "model_not_found",
                status_code,
                "The configured Google GenAI model was not found",
            )
        if status_code == 429 or any(
            marker in details
            for marker in ("rate limit", "quota", "resource exhausted")
        ):
            return _ProviderErrorDetails(
                "quota_rate_limit",
                status_code,
                "Google GenAI quota or rate limit exceeded",
            )
        if status_code is not None and 500 <= status_code <= 599:
            return _ProviderErrorDetails(
                "transient_provider",
                status_code,
                "The Google GenAI provider is temporarily unavailable",
            )
        return _ProviderErrorDetails(
            "provider_error",
            status_code,
            "The Google GenAI provider request failed",
        )

    @staticmethod
    def _status_code(error: Exception) -> int | None:
        candidates = (
            getattr(error, "status_code", None),
            getattr(error, "response", None),
        )
        for candidate in candidates:
            if hasattr(candidate, "status_code"):
                candidate = candidate.status_code
            if isinstance(candidate, int):
                return candidate
            if isinstance(candidate, str) and candidate.isdigit():
                return int(candidate)
        code = getattr(error, "code", None)
        if isinstance(code, int):
            return code
        if isinstance(code, str) and code.isdigit():
            return int(code)
        return None
