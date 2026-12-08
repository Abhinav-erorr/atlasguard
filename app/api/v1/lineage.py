"""Lineage registration and traversal endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db_session
from app.models.schema import LineageEdge, SchemaVersion
from app.schemas.lineage import LineageEdgeCreate, LineageEdgeRead, LineageRead
from app.security import require_api_key
from app.services.lineage import json_pointer_exists, list_reachable_lineage
from app.services.schemas import get_schema_version

router = APIRouter(
    prefix="/lineage",
    tags=["lineage"],
    dependencies=[Depends(require_api_key)],
)
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post("", response_model=LineageEdgeRead, status_code=status.HTTP_201_CREATED)
async def create_lineage_edge(
    payload: LineageEdgeCreate,
    session: DatabaseSession,
) -> LineageEdgeRead:
    """Register a directed dependency between two existing schema assets."""

    names = {payload.upstream_name, payload.downstream_name}
    existing = set(
        (
            await session.scalars(
                select(SchemaVersion.name).where(SchemaVersion.name.in_(names)).distinct()
            )
        ).all()
    )
    missing = sorted(names - existing)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Schema not found: {', '.join(missing)}.",
        )
    upstream = await get_schema_version(session, payload.upstream_name)
    downstream = await get_schema_version(session, payload.downstream_name)
    if upstream is None or downstream is None:
        raise HTTPException(status_code=404, detail="Schema not found.")
    if payload.upstream_field and not json_pointer_exists(
        upstream.document,
        payload.upstream_field,
    ):
        raise HTTPException(status_code=422, detail="Upstream field mapping does not exist.")
    if payload.downstream_field and not json_pointer_exists(
        downstream.document,
        payload.downstream_field,
    ):
        raise HTTPException(status_code=422, detail="Downstream field mapping does not exist.")

    edge = LineageEdge(**payload.model_dump())
    session.add(edge)
    try:
        await session.commit()
        await session.refresh(edge)
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This lineage edge already exists.",
        ) from exc
    return LineageEdgeRead.model_validate(edge)


@router.get("/{schema_name}", response_model=LineageRead)
async def get_lineage(
    schema_name: str,
    session: DatabaseSession,
) -> LineageRead:
    """Return all directed dependencies reachable from a schema."""

    exists = await session.scalar(
        select(SchemaVersion.id).where(SchemaVersion.name == schema_name).limit(1)
    )
    if exists is None:
        raise HTTPException(status_code=404, detail="Schema not found.")
    edges = await list_reachable_lineage(session, schema_name)
    return LineageRead(
        schema_name=schema_name,
        edges=[LineageEdgeRead.model_validate(edge) for edge in edges],
    )
