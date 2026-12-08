"""Tests for the read-only public demo and production API-key gate."""

import pytest
from httpx import AsyncClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.engine import make_url

from app.config import Settings


async def test_public_demo_returns_impact_without_writing_contracts(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/v1/demo")

    assert response.status_code == 200
    result = response.json()
    assert result["diff"]["compatibility"] == "breaking"
    assert result["impact"]["impacts"][0]["schema_name"] == "invoices-demo"
    assert result["impact"]["impacts"][0]["affected_fields"] == [
        "/properties/customer_id/format",
        "/properties/customer_id/type",
    ]
    assert result["explanation"]["configured"] is False
    schemas = await client.get("/api/v1/schemas")
    assert schemas.status_code == 200
    assert schemas.json() == []


async def test_production_contract_api_requires_the_configured_api_key(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        environment="production",
        api_key=SecretStr("test-write-key"),
    )
    monkeypatch.setattr("app.security.get_settings", lambda: settings)

    unauthorized = await client.get("/api/v1/schemas")
    invalid_key = await client.get(
        "/api/v1/schemas",
        headers={"X-API-Key": "wrong-key"},
    )
    authorized = await client.get(
        "/api/v1/schemas",
        headers={"X-API-Key": "test-write-key"},
    )
    unauthorized_write = await client.post(
        "/api/v1/schemas",
        json={
            "name": "protected",
            "schema_type": "json-schema",
            "document": {"type": "object"},
        },
    )
    authorized_write = await client.post(
        "/api/v1/schemas",
        headers={"X-API-Key": "test-write-key"},
        json={
            "name": "protected",
            "schema_type": "json-schema",
            "document": {"type": "object"},
        },
    )
    public_demo = await client.get("/api/v1/demo")

    assert unauthorized.status_code == 401
    assert unauthorized.headers["www-authenticate"] == "ApiKey"
    assert invalid_key.status_code == 401
    assert authorized.status_code == 200
    assert unauthorized_write.status_code == 401
    assert authorized_write.status_code == 201
    assert public_demo.status_code == 200


async def test_openapi_documents_api_key_only_for_private_api_routers(
    client: AsyncClient,
) -> None:
    document = (await client.get("/openapi.json")).json()

    assert "APIKeyHeader" in document["components"]["securitySchemes"]
    assert document["paths"]["/api/v1/schemas"]["get"]["security"] == [{"APIKeyHeader": []}]
    assert "security" not in document["paths"]["/api/v1/demo"]["get"]


def test_production_settings_require_an_api_key() -> None:
    with pytest.raises(ValidationError, match="ATLASGUARD_API_KEY is required"):
        Settings(
            database_url="sqlite+aiosqlite:///:memory:",
            environment="production",
        )


def test_standard_hosted_postgres_url_is_adapted_for_asyncpg() -> None:
    settings = Settings(
        database_url=(
            "postgresql://db-user:secret@db.example.test/atlasguard"
            "?sslmode=require&channel_binding=require"
        ),
    )
    url = make_url(settings.database_url)

    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "secret"
    assert url.query["ssl"] == "require"
    assert "channel_binding" not in url.query
