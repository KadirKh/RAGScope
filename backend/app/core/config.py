from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


class Settings(BaseSettings):
    app_name: str = "RAGScope"
    app_env: Literal["development", "production"] = "development"
    log_level: str = "INFO"
    frontend_origins: str | None = Field(
        default=None,
        validation_alias=AliasChoices("FRONTEND_ORIGINS", "ALLOWED_FRONTEND_ORIGINS"),
    )
    data_dir: Path = Field(default=DEFAULT_DATA_DIR, validation_alias="DATA_DIR")
    database_path: Path | None = Field(default=None, validation_alias="DATABASE_PATH")
    max_upload_bytes: int = Field(
        default=25 * 1024 * 1024,
        validation_alias="MAX_UPLOAD_BYTES",
    )
    port: int = Field(default=8000, validation_alias="PORT")
    google_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    )
    google_genai_model: str = Field(
        default="gemini-3.5-flash",
        validation_alias="GOOGLE_GENAI_MODEL",
    )
    jwt_secret_key: str | None = Field(default=None, validation_alias="JWT_SECRET_KEY")
    jwt_algorithm: Literal["HS256"] = Field(default="HS256", validation_alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(
        default=30, validation_alias="ACCESS_TOKEN_EXPIRE_MINUTES"
    )
    auth_rate_limit: int = Field(default=5, validation_alias="AUTH_RATE_LIMIT")
    auth_rate_window_seconds: int = Field(
        default=300, validation_alias="AUTH_RATE_WINDOW_SECONDS"
    )
    max_question_length: int = Field(default=4000, validation_alias="MAX_QUESTION_LENGTH")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("frontend_origins")
    @classmethod
    def validate_frontend_origins(cls, value: str | None) -> str | None:
        if value is None:
            return None
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if any(origin == "*" for origin in origins):
            raise ValueError("frontend origins must not contain a wildcard")
        return ",".join(origins)

    @field_validator("max_upload_bytes")
    @classmethod
    def validate_upload_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("MAX_UPLOAD_BYTES must be greater than zero")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: str | None) -> str | None:
        if value is not None and len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        if value in {
            "development-only-secret-key-change-me-0123456789",
            "change-me",
            "changeme",
        }:
            raise ValueError("JWT_SECRET_KEY must not use a known placeholder")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if not isinstance(getattr(logging, normalized, None), int):
            raise ValueError(  # noqa: TRY004
                "LOG_LEVEL must be a valid Python logging level"
            )
        return normalized

    @field_validator("port")
    @classmethod
    def validate_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("PORT must be between 1 and 65535")
        return value

    @field_validator("auth_rate_limit", "auth_rate_window_seconds", "max_question_length")
    @classmethod
    def validate_positive_limits(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Security limits must be greater than zero")
        return value

    @model_validator(mode="after")
    def validate_production_requirements(self) -> Settings:
        if self.app_env == "production":
            if not self.google_api_key:
                raise ValueError("GEMINI_API_KEY is required when APP_ENV=production")
            if not self.frontend_origins:
                raise ValueError("FRONTEND_ORIGINS is required when APP_ENV=production")
            if not self.jwt_secret_key:
                raise ValueError("JWT_SECRET_KEY is required when APP_ENV=production")
        if self.access_token_expire_minutes < 1:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be greater than zero")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        configured = self.frontend_origins
        if configured is None and self.app_env == "development":
            configured = "http://localhost:5173,http://127.0.0.1:5173"
        return [origin for origin in (configured or "").split(",") if origin]

    @property
    def resolved_database_path(self) -> Path:
        return self.database_path or self.data_dir / "ragscope.sqlite3"


def get_settings() -> Settings:
    return Settings()
