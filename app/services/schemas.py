"""Schema validation and version registration service."""

from typing import Any

from jsonschema.validators import validator_for
from openapi_spec_validator import validate as validate_openapi
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schema import SchemaCounter, SchemaVersion
from app.schemas.registry import SchemaRegistration, SchemaType


def _validate_local_references(value: Any) -> None:
    """Prevent schema validation from resolving remote references."""

    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, dict):
            for reference_key in ("$ref", "$dynamicRef", "$recursiveRef"):
                reference = current.get(reference_key)
                if isinstance(reference, str) and not reference.startswith("#"):
                    raise ValueError("External schema references are not supported.")
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)


def validate_schema_document(schema_type: SchemaType, document: dict[str, Any]) -> None:
    """Reject documents that do not conform to their declared schema format."""

    _validate_local_references(document)
    if schema_type == "openapi":
        validate_openapi(document)
        return
    validator_for(document).check_schema(document)


async def register_schema(
    session: AsyncSession,
    registration: SchemaRegistration,
) -> SchemaVersion:
    """Atomically allocate a version and persist its validated document."""

    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        version: int = (
            await session.execute(
                postgresql_insert(SchemaCounter)
                .values(name=registration.name, last_version=1)
                .on_conflict_do_update(
                    index_elements=[SchemaCounter.name],
                    set_={"last_version": SchemaCounter.last_version + 1},
                )
                .returning(SchemaCounter.last_version)
            )
        ).scalar_one()
    elif dialect == "sqlite":
        version = (
            await session.execute(
                sqlite_insert(SchemaCounter)
                .values(name=registration.name, last_version=1)
                .on_conflict_do_update(
                    index_elements=[SchemaCounter.name],
                    set_={"last_version": SchemaCounter.last_version + 1},
                )
                .returning(SchemaCounter.last_version)
            )
        ).scalar_one()
    else:
        raise RuntimeError(f"Unsupported database dialect for version allocation: {dialect}")

    schema_version = SchemaVersion(
        name=registration.name,
        version=version,
        schema_type=registration.schema_type,
        description=registration.description,
        document=registration.document,
    )
    session.add(schema_version)
    await session.commit()
    await session.refresh(schema_version)
    return schema_version


async def get_schema_version(
    session: AsyncSession,
    name: str,
    version: int | None = None,
) -> SchemaVersion | None:
    """Get a requested version, or the latest version when omitted."""

    statement = select(SchemaVersion).where(SchemaVersion.name == name)
    if version is not None:
        statement = statement.where(SchemaVersion.version == version)
    else:
        statement = statement.order_by(SchemaVersion.version.desc())
    return await session.scalar(statement.limit(1))


async def list_latest_schemas(
    session: AsyncSession,
    *,
    offset: int,
    limit: int,
) -> list[SchemaVersion]:
    """Return the latest version for each schema name."""

    latest = (
        select(SchemaVersion.name, func.max(SchemaVersion.version).label("version"))
        .group_by(SchemaVersion.name)
        .subquery()
    )
    statement = (
        select(SchemaVersion)
        .join(
            latest,
            (SchemaVersion.name == latest.c.name) & (SchemaVersion.version == latest.c.version),
        )
        .order_by(SchemaVersion.name)
        .offset(offset)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())


async def list_schema_versions(
    session: AsyncSession,
    name: str,
    *,
    offset: int,
    limit: int,
) -> list[SchemaVersion]:
    """Return versions of one schema from newest to oldest."""

    statement = (
        select(SchemaVersion)
        .where(SchemaVersion.name == name)
        .order_by(SchemaVersion.version.desc())
        .offset(offset)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())
