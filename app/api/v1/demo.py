"""Read-only sample change analysis for the public homepage."""

from typing import Any

from fastapi import APIRouter

from app.schemas.lineage import (
    DemoRead,
    ImpactAnalysis,
    ImpactEvidence,
    SchemaImpact,
)
from app.services.explanations import deterministic_explanation
from app.services.schema_diff import diff_schema_documents

router = APIRouter(prefix="/demo", tags=["demo"])

_CUSTOMER_V1: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "name": {"type": "string"},
    },
    "required": ["id", "name"],
}
_CUSTOMER_V2: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "integer"},
        "name": {"type": "string"},
        "email": {"type": "string", "format": "email"},
    },
    "required": ["id", "name", "email"],
}


@router.get("", response_model=DemoRead)
async def get_demo_analysis() -> DemoRead:
    """Return a fixed analysis without creating or changing any records."""

    customer_name = "customers-demo"
    invoice_name = "invoices-demo"
    diff = diff_schema_documents(
        name=customer_name,
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        before=_CUSTOMER_V1,
        after=_CUSTOMER_V2,
    )
    evidence = [
        ImpactEvidence(
            id=f"{customer_name}@1->2#{index}",
            source_schema=customer_name,
            source_version=2,
            path=change.path,
            change=change.change,
            compatibility=change.compatibility,
            severity=change.severity,
            before=change.before,
            after=change.after,
        )
        for index, change in enumerate(diff.changes, start=1)
    ]
    mapped_evidence = [
        item
        for item in evidence
        if item.path == "/properties/id" or item.path.startswith("/properties/id/")
    ]
    impact = ImpactAnalysis(
        source_schema=customer_name,
        schema_type="json-schema",
        from_version=1,
        to_version=2,
        compatibility=diff.compatibility,
        severity=diff.severity,
        evidence=evidence,
        impacts=[
            SchemaImpact(
                schema_name=invoice_name,
                lineage_path=[customer_name, invoice_name],
                affected_fields=[
                    f"/properties/customer_id{item.path[len('/properties/id') :]}"
                    for item in mapped_evidence
                ],
                field_mapping_complete=True,
                evidence_ids=[item.id for item in mapped_evidence],
                compatibility=max(
                    (item.compatibility for item in mapped_evidence),
                    key={"non-breaking": 0, "review": 1, "breaking": 2}.__getitem__,
                    default="non-breaking",
                ),
                severity=max(
                    (item.severity for item in mapped_evidence),
                    key={"info": 0, "low": 1, "medium": 2, "high": 3}.__getitem__,
                    default="info",
                ),
            )
        ],
    )
    return DemoRead(
        customer_schema_name=customer_name,
        invoice_schema_name=invoice_name,
        diff=diff,
        impact=impact,
        explanation=deterministic_explanation(impact),
    )
