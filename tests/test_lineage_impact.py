"""Lineage and impact endpoint tests."""

from httpx import AsyncClient
from pydantic import SecretStr

from app.config import Settings


async def _register(
    client: AsyncClient,
    name: str,
    document: dict[str, object],
) -> None:
    response = await client.post(
        "/api/v1/schemas",
        json={"name": name, "schema_type": "json-schema", "document": document},
    )
    assert response.status_code == 201


async def test_lineage_registration_and_transitive_query(client: AsyncClient) -> None:
    document = {"type": "object"}
    for name in ("customers", "billing", "reports"):
        await _register(client, name, document)

    for upstream, downstream in (("customers", "billing"), ("billing", "reports")):
        response = await client.post(
            "/api/v1/lineage",
            json={"upstream_name": upstream, "downstream_name": downstream},
        )
        assert response.status_code == 201
    duplicate = await client.post(
        "/api/v1/lineage",
        json={"upstream_name": "customers", "downstream_name": "billing"},
    )
    assert duplicate.status_code == 409

    result = await client.get("/api/v1/lineage/customers")
    assert [edge["downstream_name"] for edge in result.json()["edges"]] == [
        "billing",
        "reports",
    ]
    assert (await client.get("/api/v1/lineage/missing")).status_code == 404


async def test_lineage_rejects_missing_duplicate_and_bad_field_mappings(
    client: AsyncClient,
) -> None:
    await _register(client, "customers", {"type": "object"})
    missing = await client.post(
        "/api/v1/lineage",
        json={"upstream_name": "customers", "downstream_name": "billing"},
    )
    malformed_mapping = await client.post(
        "/api/v1/lineage",
        json={
            "upstream_name": "customers",
            "downstream_name": "customers",
            "upstream_field": "/id",
            "downstream_field": "/id",
        },
    )

    assert missing.status_code == 404
    assert malformed_mapping.status_code == 422


async def test_lineage_rejects_nonexistent_mapped_fields(client: AsyncClient) -> None:
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "string"}}},
    )
    await _register(
        client,
        "billing",
        {"type": "object", "properties": {"customer_id": {"type": "string"}}},
    )
    response = await client.post(
        "/api/v1/lineage",
        json={
            "upstream_name": "customers",
            "downstream_name": "billing",
            "upstream_field": "/properties/missing",
            "downstream_field": "/properties/customer_id",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Upstream field mapping does not exist."


async def test_impact_follows_field_mapping_and_cites_diff_evidence(
    client: AsyncClient,
) -> None:
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "string"}}},
    )
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "integer"}}},
    )
    await _register(
        client,
        "billing",
        {"type": "object", "properties": {"customer_id": {"type": "string"}}},
    )
    await client.post(
        "/api/v1/lineage",
        json={
            "upstream_name": "customers",
            "downstream_name": "billing",
            "upstream_field": "/properties/id",
            "downstream_field": "/properties/customer_id",
        },
    )

    response = await client.get(
        "/api/v1/schemas/customers/impact",
        params={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["compatibility"] == "breaking"
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["path"] == "/properties/id/type"
    assert result["impacts"] == [
        {
            "schema_name": "billing",
            "lineage_path": ["customers", "billing"],
            "affected_fields": ["/properties/customer_id/type"],
            "field_mapping_complete": True,
            "evidence_ids": [result["evidence"][0]["id"]],
            "compatibility": "breaking",
            "severity": "high",
        }
    ]


async def test_unmapped_lineage_reports_schema_level_impact(
    client: AsyncClient,
) -> None:
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "string"}}},
    )
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "integer"}}},
    )
    await _register(
        client,
        "billing",
        {"type": "object", "properties": {"customer_id": {"type": "string"}}},
    )
    await client.post(
        "/api/v1/lineage",
        json={"upstream_name": "customers", "downstream_name": "billing"},
    )

    response = await client.get(
        "/api/v1/schemas/customers/impact",
        params={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 200
    impact = response.json()["impacts"][0]
    assert impact["schema_name"] == "billing"
    assert impact["affected_fields"] == []
    assert impact["field_mapping_complete"] is False
    assert impact["evidence_ids"] == ["customers@1->2#1"]

    explanation = await client.post(
        "/api/v1/schemas/customers/explain",
        json={"from_version": 1, "to_version": 2},
    )
    assert explanation.status_code == 200
    assert "affected fields are not fully mapped" in explanation.json()["findings"][0]["text"]


async def test_explanation_uses_deterministic_cited_fallback_when_unconfigured(
    client: AsyncClient,
) -> None:
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "string"}}},
    )
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "integer"}}},
    )

    response = await client.post(
        "/api/v1/schemas/customers/explain",
        json={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["configured"] is False
    assert "breaking" in result["summary"]
    assert result["summary_evidence_ids"] == ["customers@1->2#1"]
    assert result["findings"][0]["evidence_ids"] == ["customers@1->2#1"]


async def test_partial_ai_configuration_returns_unavailable_response(
    client: AsyncClient,
    monkeypatch,
) -> None:
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "string"}}},
    )
    await _register(
        client,
        "customers",
        {"type": "object", "properties": {"id": {"type": "integer"}}},
    )
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        ai_base_url="https://api.example.test/v1",
        ai_api_key=SecretStr("secret"),
    )
    monkeypatch.setattr("app.api.v1.schemas.get_settings", lambda: settings)

    response = await client.post(
        "/api/v1/schemas/customers/explain",
        json={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "HTTP_ERROR"
