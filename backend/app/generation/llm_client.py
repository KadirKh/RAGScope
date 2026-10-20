from __future__ import annotations

from typing import Protocol

from app.core.config import Settings, get_settings


class LLMClientError(RuntimeError):
    """A safe, user-facing generation failure without provider details."""


class AnswerGenerator(Protocol):
    def generate(self, prompt: str) -> str: ...


class GoogleGenAIClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = None

    def _get_client(self):
        if not self.settings.google_api_key:
            raise LLMClientError("Google GenAI credentials are not configured")
        if self._client is None:
            try:
                from google import genai

                self._client = genai.Client(api_key=self.settings.google_api_key)
            except Exception as exc:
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
            raise LLMClientError("The Google GenAI provider request failed") from exc
        if not isinstance(text, str) or not text.strip():
            raise LLMClientError("The Google GenAI provider returned an empty response")
        return text.strip()
