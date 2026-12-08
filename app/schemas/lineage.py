"""Lineage and impact analysis request/response models."""

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.registry import (
    ChangeKind,
    Compatibility,
    SchemaDiffRead,
    SchemaType,
    Severity,
)


class LineageEdgeCreate(BaseModel):
    """A directed dependency between two registered schemas."""

    model_config = ConfigDict(extra="forbid")

    upstream_name: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )
    downstream_name: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )
    upstream_field: str | None = Field(default=None, max_length=500)
    downstream_field: str | None = Field(default=None, max_length=500)
    relationship: str = Field(default="depends_on", min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("upstream_field", "downstream_field")
    @classmethod
    def validate_json_pointer(cls, value: str | None) -> str | None:
        if value is not None and (
            not value.startswith("/") or re.search(r"~(?![01])", value) is not None
        ):
            raise ValueError("Field mappings must be valid JSON Pointer paths.")
        return value

    @model_validator(mode="after")
    def validate_edge(self) -> "LineageEdgeCreate":
        if self.upstream_name == self.downstream_name:
            raise ValueError("A schema cannot depend on itself.")
        if (self.upstream_field is None) != (self.downstream_field is None):
            raise ValueError("Provide both field mapping paths or neither.")
        return self


class LineageEdgeRead(LineageEdgeCreate):
    """A stored directed schema dependency."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime


class LineageRead(BaseModel):
    """All reachable edges from a registered schema."""

    schema_name: str
    edges: list[LineageEdgeRead]


class ImpactEvidence(BaseModel):
    """A diff finding that supports an impact result."""

    id: str
    source_schema: str
    source_version: int
    path: str
    change: ChangeKind
    compatibility: Compatibility
    severity: Severity
    before: Any = None
    after: Any = None


class SchemaImpact(BaseModel):
    """One downstream schema affected by a source version change."""

    schema_name: str
    lineage_path: list[str]
    affected_fields: list[str]
    field_mapping_complete: bool
    evidence_ids: list[str]
    compatibility: Compatibility
    severity: Severity


class ImpactAnalysis(BaseModel):
    """A source diff plus traceable downstream impacts."""

    source_schema: str
    schema_type: SchemaType
    from_version: int
    to_version: int
    compatibility: Compatibility
    severity: Severity
    evidence: list[ImpactEvidence]
    impacts: list[SchemaImpact]


class ExplainRequest(BaseModel):
    """Version pair to explain using its deterministic impact analysis."""

    model_config = ConfigDict(extra="forbid")

    from_version: int = Field(ge=1)
    to_version: int = Field(ge=1)


class ExplanationFinding(BaseModel):
    """An explanation statement tied to returned analysis evidence."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=1000)
    evidence_ids: list[str] = Field(min_length=1)


class ExplanationRead(BaseModel):
    """Grounded AI explanation or deterministic unconfigured fallback."""

    configured: bool
    model: str | None
    summary: str
    summary_evidence_ids: list[str]
    findings: list[ExplanationFinding]


class ExplanationPayload(BaseModel):
    """Strictly structured response required from an AI provider."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=2000)
    summary_evidence_ids: list[str] = Field(min_length=1, max_length=100)
    findings: list[ExplanationFinding] = Field(max_length=30)


class DemoRead(BaseModel):
    """A read-only, deterministic sample analysis for the public walkthrough."""

    customer_schema_name: str
    invoice_schema_name: str
    diff: SchemaDiffRead
    impact: ImpactAnalysis
    explanation: ExplanationRead
