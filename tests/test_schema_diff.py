"""Schema diff API tests."""

from httpx import AsyncClient

from app.services.schema_diff import diff_schema_documents


async def test_ci_check_reports_breaking_change_without_persisting(
    client: AsyncClient,
) -> None:
    before = {"type": "object", "properties": {"id": {"type": "string"}}}
    after = {"type": "object", "properties": {"id": {"type": "integer"}}}

    response = await client.post(
        "/api/v1/schemas/ci/check",
        json={
            "name": "customer",
            "schema_type": "json-schema",
            "before": before,
            "after": after,
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["passed"] is False
    assert result["exit_code"] == 1
    assert result["diff"]["compatibility"] == "breaking"
    assert (await client.get("/api/v1/schemas")).json() == []


async def test_diff_reports_field_changes_and_compatibility(client: AsyncClient) -> None:
    old_document = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "required": ["id"],
    }
    new_document = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "display/name": {"type": "string"},
        },
        "required": ["id", "display/name"],
    }
    for document in (old_document, new_document):
        response = await client.post(
            "/api/v1/schemas",
            json={"name": "users", "schema_type": "json-schema", "document": document},
        )
        assert response.status_code == 201

    response = await client.get(
        "/api/v1/schemas/users/diff",
        params={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["compatibility"] == "breaking"
    assert result["severity"] == "high"
    assert [(change["path"], change["change"]) for change in result["changes"]] == [
        ("/properties/display~1name", "added"),
        ("/properties/id/type", "modified"),
        ("/required/1", "added"),
    ]
    assert result["changes"][0]["compatibility"] == "non-breaking"
    assert result["changes"][1]["compatibility"] == "breaking"
    assert result["changes"][2]["severity"] == "high"


async def test_diff_handles_openapi_path_removal(client: AsyncClient) -> None:
    documents = (
        {
            "openapi": "3.1.0",
            "info": {"title": "Users API", "version": "1.0.0"},
            "paths": {"/users": {"get": {"responses": {"200": {"description": "OK"}}}}},
        },
        {
            "openapi": "3.1.0",
            "info": {"title": "Users API", "version": "1.1.0"},
            "paths": {},
        },
    )
    for document in documents:
        response = await client.post(
            "/api/v1/schemas",
            json={"name": "users-api", "schema_type": "openapi", "document": document},
        )
        assert response.status_code == 201

    response = await client.get(
        "/api/v1/schemas/users-api/diff",
        params={"from_version": 1, "to_version": 2},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["compatibility"] == "breaking"
    path_removal = next(
        change for change in result["changes"] if change["path"] == "/paths/~1users"
    )
    assert path_removal["change"] == "removed"
    assert path_removal["compatibility"] == "breaking"


async def test_diff_rejects_missing_versions_and_mixed_schema_types(
    client: AsyncClient,
) -> None:
    await client.post(
        "/api/v1/schemas",
        json={
            "name": "mixed",
            "schema_type": "json-schema",
            "document": {"type": "object"},
        },
    )
    await client.post(
        "/api/v1/schemas",
        json={
            "name": "mixed",
            "schema_type": "openapi",
            "document": {
                "openapi": "3.1.0",
                "info": {"title": "Mixed API", "version": "1.0"},
                "paths": {},
            },
        },
    )

    mixed = await client.get(
        "/api/v1/schemas/mixed/diff",
        params={"from_version": 1, "to_version": 2},
    )
    missing = await client.get(
        "/api/v1/schemas/mixed/diff",
        params={"from_version": 1, "to_version": 3},
    )

    assert mixed.status_code == 422
    assert missing.status_code == 404


def test_diff_order_is_independent_of_document_key_order() -> None:
    before = {"properties": {"z": {"type": "string"}, "a": {"type": "string"}}}
    after = {"properties": {"a": {"type": "integer"}, "z": {"type": "integer"}}}

    forward = diff_schema_documents(
        name="ordered",
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before=before,
        after=after,
    )
    reversed_order = diff_schema_documents(
        name="ordered",
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before={"properties": dict(reversed(list(before["properties"].items())))},
        after={"properties": dict(reversed(list(after["properties"].items())))},
    )

    assert forward.model_dump() == reversed_order.model_dump()
    assert [change.path for change in forward.changes] == [
        "/properties/a/type",
        "/properties/z/type",
    ]


def test_diff_classifies_constraint_and_enum_changes() -> None:
    result = diff_schema_documents(
        name="constraints",
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before={"maximum": 10, "enum": ["small", "medium"]},
        after={"maximum": 5, "enum": ["small"]},
    )

    changes = {change.path: change for change in result.changes}
    assert changes["/maximum"].compatibility == "breaking"
    assert changes["/enum/1"].compatibility == "breaking"
    assert result.compatibility == "breaking"


def test_set_like_schema_arrays_ignore_order_and_use_pointer_indexes() -> None:
    unchanged = diff_schema_documents(
        name="set-order",
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before={"required": ["id", "name"]},
        after={"required": ["name", "id"]},
    )
    changed = diff_schema_documents(
        name="set-change",
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before={"required": ["id"]},
        after={"required": ["id", "email"]},
    )

    assert unchanged.changes == []
    assert changed.changes[0].path == "/required/1"
