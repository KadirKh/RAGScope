from pathlib import Path

import pytest
from app.core.config import Settings
from pydantic import ValidationError


def test_development_defaults_are_safe() -> None:
    settings = Settings(
        _env_file=None,
        jwt_secret_key="test-only-jwt-secret-key-with-32-characters",
    )

    assert settings.app_env == "development"
    assert settings.allowed_origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    assert settings.max_upload_bytes == 25 * 1024 * 1024
    assert settings.port == 8000
    assert settings.resolved_database_path == settings.data_dir / "ragscope.sqlite3"


def test_production_requires_credentials_and_explicit_origins() -> None:
    with pytest.raises(ValidationError, match="GEMINI_API_KEY"):
        Settings(_env_file=None, app_env="production")


def test_production_rejects_placeholder_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            google_api_key="test-key",
            frontend_origins="https://app.example.test",
            jwt_secret_key="development-only-secret-key-change-me-0123456789",
        )


def test_production_requires_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            google_api_key="test-key",
            frontend_origins="https://app.example.test",
            jwt_secret_key="",
        )


def test_explicit_production_configuration_and_paths() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        google_api_key="test-key",
        frontend_origins="https://app.example.test",
        data_dir=Path("custom-data"),
        database_path=Path("custom.sqlite3"),
        jwt_secret_key="test-secret-key-that-is-at-least-32-characters",
        max_upload_bytes=1024,
        port=9000,
    )

    assert settings.allowed_origins == ["https://app.example.test"]
    assert settings.resolved_database_path == Path("custom.sqlite3")
    assert settings.max_upload_bytes == 1024
    assert settings.port == 9000


def test_invalid_origins_and_runtime_values_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, frontend_origins="*")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_upload_bytes=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=70000)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="not-a-level")
