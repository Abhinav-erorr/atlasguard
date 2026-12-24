"""Schema registry API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from jsonschema.exceptions import SchemaError
from openapi_spec_validator.exceptions import OpenAPISpecValidatorError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db_session
from app.schemas.lineage import ExplainRequest, ExplanationRead, ImpactAnalysis
from app.schemas.registry import (
    CIChangeCheck,
    CIChangeResult,
    SchemaDiffRead,
    SchemaRegistration,
    SchemaType,
    SchemaVersionRead,
    SchemaVersionSummary,
)
from app.security import require_api_key
from app.services.explanations import AIProviderError, explain_impact
from app.services.impact import analyze_impact
from app.services.schema_diff import diff_schema_documents
from app.services.schemas import (
    get_schema_version,
    list_latest_schemas,
    list_schema_versions,
    register_schema,
    validate_schema_document,
)

router = APIRouter(
    prefix="/schemas",
    tags=["schemas"],
    dependencies=[Depends(require_api_key)],
)
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post("/ci/check", response_model=CIChangeResult)
async def check_schema_change_for_ci(check: CIChangeCheck) -> CIChangeResult:
    """Compare CI-provided documents without registering or mutating versions."""

    try:
        validate_schema_document(check.schema_type, check.before)
        validate_schema_document(check.schema_type, check.after)
    except (OpenAPISpecValidatorError, SchemaError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Schema document is invalid.") from exc
    diff = diff_schema_documents(
        name=check.name,
        schema_type=check.schema_type,
        from_version=1,
        to_version=2,
        before=check.before,
        after=check.after,
    )
    failed = diff.compatibility == "breaking" or (
        check.fail_on_review and diff.compatibility == "review"
    )
    return CIChangeResult(passed=not failed, exit_code=1 if failed else 0, diff=diff)


@router.post("", response_model=SchemaVersionRead, status_code=201)
async def create_schema(
    registration: SchemaRegistration,
    session: DatabaseSession,
) -> SchemaVersionRead:
    """Validate and register a new version of a schema document."""

    try:
        validate_schema_document(registration.schema_type, registration.document)
    except (OpenAPISpecValidatorError, SchemaError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Schema document is invalid.") from exc
    return SchemaVersionRead.model_validate(await register_schema(session, registration))


@router.get("", response_model=list[SchemaVersionSummary])
async def get_schemas(
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[SchemaVersionSummary]:
    """List the latest version of each registered schema."""

    records = await list_latest_schemas(session, offset=offset, limit=limit)
    return [SchemaVersionSummary.model_validate(record) for record in records]


@router.get("/{name}/versions", response_model=list[SchemaVersionSummary])
async def get_schema_versions(
    name: str,
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[SchemaVersionSummary]:
    """List versions of a schema, newest first."""

    records = await list_schema_versions(session, name, offset=offset, limit=limit)
    return [SchemaVersionSummary.model_validate(record) for record in records]


@router.get("/{name}/versions/{version}", response_model=SchemaVersionRead)
async def get_schema_version_detail(
    name: str,
    version: int,
    session: DatabaseSession,
) -> SchemaVersionRead:
    """Fetch one immutable schema version and its content."""

    record = await get_schema_version(session, name, version)
    if record is None:
        raise HTTPException(status_code=404, detail="Schema version not found.")
    return SchemaVersionRead.model_validate(record)


@router.get("/{name}/diff", response_model=SchemaDiffRead)
async def get_schema_diff(
    name: str,
    session: DatabaseSession,
    from_version: Annotated[int, Query(ge=1)],
    to_version: Annotated[int, Query(ge=1)],
) -> SchemaDiffRead:
    """Compare two registered schema versions."""

    before = await get_schema_version(session, name, from_version)
    after = await get_schema_version(session, name, to_version)
    if before is None or after is None:
        raise HTTPException(status_code=404, detail="Schema version not found.")
    if before.schema_type != after.schema_type:
        raise HTTPException(
            status_code=422,
            detail="Schema versions must use the same schema type.",
        )
    schema_type: SchemaType
    if before.schema_type == "openapi":
        schema_type = "openapi"
    elif before.schema_type == "json-schema":
        schema_type = "json-schema"
    else:
        raise HTTPException(status_code=500, detail="Stored schema type is invalid.")
    return diff_schema_documents(
        name=name,
        schema_type=schema_type,
        from_version=from_version,
        to_version=to_version,
        before=before.document,
        after=after.document,
    )


@router.get("/{name}/impact", response_model=ImpactAnalysis)
async def get_schema_impact(
    name: str,
    session: DatabaseSession,
    from_version: Annotated[int, Query(ge=1)],
    to_version: Annotated[int, Query(ge=1)],
) -> ImpactAnalysis:
    """Assess downstream contracts affected by a registered schema change."""

    before = await get_schema_version(session, name, from_version)
    after = await get_schema_version(session, name, to_version)
    if before is None or after is None:
        raise HTTPException(status_code=404, detail="Schema version not found.")
    if before.schema_type != after.schema_type:
        raise HTTPException(
            status_code=422,
            detail="Schema versions must use the same schema type.",
        )
    schema_type: SchemaType
    if before.schema_type == "openapi":
        schema_type = "openapi"
    elif before.schema_type == "json-schema":
        schema_type = "json-schema"
    else:
        raise HTTPException(status_code=500, detail="Stored schema type is invalid.")
    return await analyze_impact(
        session,
        name=name,
        schema_type=schema_type,
        from_version=from_version,
        to_version=to_version,
        before=before.document,
        after=after.document,
    )


@router.post("/{name}/explain", response_model=ExplanationRead)
async def explain_schema_change(
    name: str,
    request: ExplainRequest,
    session: DatabaseSession,
) -> ExplanationRead:
    """Explain a change using cited evidence, or return a deterministic fallback."""

    before = await get_schema_version(session, name, request.from_version)
    after = await get_schema_version(session, name, request.to_version)
    if before is None or after is None:
        raise HTTPException(status_code=404, detail="Schema version not found.")
    if before.schema_type != after.schema_type:
        raise HTTPException(
            status_code=422,
            detail="Schema versions must use the same schema type.",
        )
    schema_type: SchemaType
    if before.schema_type == "openapi":
        schema_type = "openapi"
    elif before.schema_type == "json-schema":
        schema_type = "json-schema"
    else:
        raise HTTPException(status_code=500, detail="Stored schema type is invalid.")
    analysis = await analyze_impact(
        session,
        name=name,
        schema_type=schema_type,
        from_version=request.from_version,
        to_version=request.to_version,
        before=before.document,
        after=after.document,
    )
    settings = get_settings()
    try:
        return await explain_impact(analysis, settings)
    except AIProviderError as exc:
        status_code = 503 if settings.ai_partially_configured else 502
        raise HTTPException(
            status_code=status_code,
            detail="AI explanation is unavailable; deterministic impact results remain available.",
        ) from exc


@router.get("/{name}", response_model=SchemaVersionRead)
async def get_latest_schema(
    name: str,
    session: DatabaseSession,
) -> SchemaVersionRead:
    """Fetch the latest version and content for a schema name."""

    record = await get_schema_version(session, name)
    if record is None:
        raise HTTPException(status_code=404, detail="Schema not found.")
    return SchemaVersionRead.model_validate(record)
