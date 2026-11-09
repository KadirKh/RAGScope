from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash

from ..persistence.repository import DocumentRepository, PersistentUser
from .config import get_settings

password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)
bearer_dependency = Depends(bearer)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    normalized = email.strip().casefold()
    if not EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Enter a valid email address")
    return normalized


def validate_password(password: str) -> None:
    if len(password) < 10 or not any(char.isalpha() for char in password) or not any(
        char.isdigit() for char in password
    ):
        raise ValueError("Password must be at least 10 characters and contain a letter and a number")


def create_access_token(user_id: str) -> str:
    settings = get_settings()
    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured")
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=settings.access_token_expire_minutes)},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def current_user(
    credentials: HTTPAuthorizationCredentials | None = bearer_dependency,
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    settings = get_settings()
    try:
        if not settings.jwt_secret_key:
            raise RuntimeError("JWT_SECRET_KEY is not configured")
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        user_id = payload["sub"]
        UUID(user_id)
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError, RuntimeError):
        raise HTTPException(status_code=401, detail="Invalid authentication token") from None
    return user_id


def user_from_token(
    user_id: str = Depends(current_user),
) -> PersistentUser:
    repository = DocumentRepository(get_settings().resolved_database_path)
    user = repository.user_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    return user
