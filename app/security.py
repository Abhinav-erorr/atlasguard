"""Authentication for APIs that expose stored contracts and lineage."""

import secrets
from typing import Annotated

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import get_settings

_API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(
    supplied_key: Annotated[str | None, Security(_API_KEY_HEADER)],
) -> None:
    """Require the configured key outside local development."""

    settings = get_settings()
    if settings.environment.casefold() != "production":
        return
    expected_key = settings.api_key.get_secret_value() if settings.api_key else ""
    if not supplied_key or not secrets.compare_digest(supplied_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid X-API-Key header is required.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
