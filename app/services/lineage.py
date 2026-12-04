"""Persistence helpers for schema lineage."""

from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schema import LineageEdge


def json_pointer_exists(document: object, pointer: str) -> bool:
    """Return whether a local JSON Pointer resolves inside a document."""

    current: object = document
    for raw_token in pointer[1:].split("/"):
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if token not in current:
                return False
            current = current[token]
        elif isinstance(current, list):
            if not token.isdecimal() or (len(token) > 1 and token.startswith("0")):
                return False
            index = int(token)
            if index >= len(current):
                return False
            current = current[index]
        else:
            return False
    return True


async def list_reachable_lineage(
    session: AsyncSession,
    schema_name: str,
) -> list[LineageEdge]:
    """Return all outgoing edges reachable from a schema in breadth-first order."""

    edges = list(
        (
            await session.scalars(
                select(LineageEdge).order_by(
                    LineageEdge.upstream_name,
                    LineageEdge.downstream_name,
                )
            )
        ).all()
    )
    adjacency: dict[str, list[LineageEdge]] = defaultdict(list)
    for edge in edges:
        adjacency[edge.upstream_name].append(edge)

    reachable: list[LineageEdge] = []
    visited_schemas = {schema_name}
    pending = deque([schema_name])
    while pending:
        upstream = pending.popleft()
        for edge in adjacency[upstream]:
            reachable.append(edge)
            if edge.downstream_name not in visited_schemas:
                visited_schemas.add(edge.downstream_name)
                pending.append(edge.downstream_name)
    return reachable
