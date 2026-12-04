"""Traceable downstream impact analysis."""

from collections import defaultdict, deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schema import LineageEdge
from app.schemas.lineage import ImpactAnalysis, ImpactEvidence, SchemaImpact
from app.schemas.registry import Compatibility, SchemaType, Severity
from app.services.schema_diff import diff_schema_documents

_COMPATIBILITY_ORDER: dict[Compatibility, int] = {
    "non-breaking": 0,
    "review": 1,
    "breaking": 2,
}
_SEVERITY_ORDER: dict[Severity, int] = {
    "info": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}


def _combine_compatibility(values: list[Compatibility]) -> Compatibility:
    return max(values, key=_COMPATIBILITY_ORDER.__getitem__, default="non-breaking")


def _combine_severity(values: list[Severity]) -> Severity:
    return max(values, key=_SEVERITY_ORDER.__getitem__, default="info")


def _mapped_path(path: str, source_field: str | None, target_field: str | None) -> str | None:
    if source_field is not None and target_field is not None:
        if path != source_field and not path.startswith(f"{source_field}/"):
            return None
        suffix = path[len(source_field) :]
        return f"{target_field}{suffix}"
    return path


async def analyze_impact(
    session: AsyncSession,
    *,
    name: str,
    schema_type: SchemaType,
    from_version: int,
    to_version: int,
    before: dict[str, Any],
    after: dict[str, Any],
) -> ImpactAnalysis:
    """Trace changed fields along registered lineage and preserve source evidence."""

    diff = diff_schema_documents(
        name=name,
        schema_type=schema_type,
        from_version=from_version,
        to_version=to_version,
        before=before,
        after=after,
    )
    evidence = [
        ImpactEvidence(
            id=f"{name}@{from_version}->{to_version}#{index}",
            source_schema=name,
            source_version=to_version,
            path=change.path,
            change=change.change,
            compatibility=change.compatibility,
            severity=change.severity,
            before=change.before,
            after=change.after,
        )
        for index, change in enumerate(diff.changes, start=1)
    ]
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

    # Each entry carries a simple path to avoid cycles and maps evidence IDs
    # to the field path at the current downstream schema.
    pending: deque[tuple[str, tuple[str, ...], dict[str, tuple[str | None, bool]]]] = deque()
    if evidence:
        pending.append((name, (name,), {item.id: (item.path, True) for item in evidence}))
    visited: set[tuple[str, str, str]] = set()
    impacts_by_name: dict[str, dict[str, Any]] = {}
    evidence_by_id = {item.id: item for item in evidence}

    while pending:
        current, lineage_path, current_fields = pending.popleft()
        for edge in adjacency[current]:
            downstream = edge.downstream_name
            if downstream in lineage_path:
                continue
            next_fields: dict[str, tuple[str | None, bool]] = {}
            for evidence_id, (field_path, mapping_complete) in current_fields.items():
                is_schema_level = edge.upstream_field is None
                if is_schema_level:
                    mapped = None
                elif field_path is None:
                    continue
                else:
                    mapped = _mapped_path(
                        field_path,
                        edge.upstream_field,
                        edge.downstream_field,
                    )
                    if mapped is None:
                        continue
                state = (downstream, evidence_id, mapped or "")
                if mapped is not None and state not in visited:
                    visited.add(state)
                    next_fields[evidence_id] = (
                        mapped,
                        mapping_complete and edge.upstream_field is not None,
                    )
                elif is_schema_level and state not in visited:
                    visited.add(state)
                    next_fields[evidence_id] = (None, False)
            if not next_fields:
                continue

            path = (*lineage_path, downstream)
            impact = impacts_by_name.setdefault(
                downstream,
                {
                    "path": path,
                    "fields": set(),
                    "evidence_ids": set(),
                    "field_mapping_complete": True,
                },
            )
            impact["fields"].update(field for field, _ in next_fields.values() if field is not None)
            impact["field_mapping_complete"] = impact["field_mapping_complete"] and all(
                complete for _, complete in next_fields.values()
            )
            impact["evidence_ids"].update(next_fields)
            pending.append((downstream, path, next_fields))

    impacts: list[SchemaImpact] = []
    for downstream, item in sorted(impacts_by_name.items()):
        evidence_ids = sorted(item["evidence_ids"])
        relevant = [evidence_by_id[evidence_id] for evidence_id in evidence_ids]
        impacts.append(
            SchemaImpact(
                schema_name=downstream,
                lineage_path=list(item["path"]),
                affected_fields=sorted(item["fields"]),
                field_mapping_complete=item["field_mapping_complete"],
                evidence_ids=evidence_ids,
                compatibility=_combine_compatibility(
                    [finding.compatibility for finding in relevant]
                ),
                severity=_combine_severity([finding.severity for finding in relevant]),
            )
        )

    return ImpactAnalysis(
        source_schema=name,
        schema_type=schema_type,
        from_version=from_version,
        to_version=to_version,
        compatibility=diff.compatibility,
        severity=diff.severity,
        evidence=evidence,
        impacts=impacts,
    )
