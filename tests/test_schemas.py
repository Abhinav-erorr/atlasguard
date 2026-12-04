"""Schema registration and versioning tests."""

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.schemas.registry import SchemaRegistration

JSON_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {"id": {"type": "integer"}},
    "required": ["id"],
    "additionalProperties": False,
}

OPENAPI_SCHEMA = {
    "openapi": "3.1.0",
    "info": {"title": "Example API", "version": "1.0.0"},
    "paths": {},
}


async def test_registers_and_reads_sequential_schema_versions(client: AsyncClient) -> None:
    first = await client.post(
        "/api/v1/schemas",
        json={"name": "users", "schema_type": "json-schema", "document": JSON_SCHEMA},
    )
    second_document = {**JSON_SCHEMA, "title": "Users"}
    second = await client.post(
        "/api/v1/schemas",
        json={"name": "users", "schema_type": "json-schema", "document": second_document},
    )

    assert first.status_code == 201
    assert first.json()["version"] == 1
    assert second.status_code == 201
    assert second.json()["version"] == 2

    latest = await client.get("/api/v1/schemas/users")
    version_list = await client.get("/api/v1/schemas/users/versions")
    first_version = await client.get("/api/v1/schemas/users/versions/1")

    assert latest.json()["version"] == 2
    assert latest.json()["document"] == second_document
    assert [item["version"] for item in version_list.json()] == [2, 1]
    assert first_version.json()["document"] == JSON_SCHEMA


async def test_registers_openapi_document_and_lists_latest(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/schemas",
        json={"name": "example-api", "schema_type": "openapi", "document": OPENAPI_SCHEMA},
    )

    assert response.status_code == 201
    assert response.json()["schema_type"] == "openapi"
    listing = await client.get("/api/v1/schemas")
    assert [item["name"] for item in listing.json()] == ["example-api"]


async def test_rejects_invalid_schema_documents(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/schemas",
        json={"name": "invalid", "schema_type": "json-schema", "document": {"type": "unknown"}},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "HTTP_ERROR"


async def test_missing_schema_version_returns_not_found(client: AsyncClient) -> None:
    response = await client.get("/api/v1/schemas/missing/versions/1")

    assert response.status_code == 404


async def test_rejects_invalid_openapi_documents(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/schemas",
        json={"name": "invalid-api", "schema_type": "openapi", "document": {"openapi": "bad"}},
    )

    assert response.status_code == 422


async def test_rejects_external_schema_references(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/schemas",
        json={
            "name": "external-ref",
            "schema_type": "json-schema",
            "document": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$ref": "https://example.test/untrusted-schema.json",
            },
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Schema document is invalid."


def test_schema_registration_rejects_documents_over_one_megabyte() -> None:
    with pytest.raises(ValidationError, match="1 MB or smaller"):
        SchemaRegistration(
            name="large",
            schema_type="json-schema",
            document={"description": "x" * 1_000_001},
        )


def test_schema_registration_rejects_non_finite_numbers() -> None:
    with pytest.raises(ValidationError, match="finite JSON numbers"):
        SchemaRegistration(
            name="not-finite",
            schema_type="json-schema",
            document={"minimum": float("nan")},
        )
