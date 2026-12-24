"""Request and response models for the schema registry."""

import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

SchemaType = Literal["openapi", "json-schema"]
Compatibility = Literal["breaking", "non-breaking", "review"]
ChangeKind = Literal["added", "removed", "modified"]
Severity = Literal["high", "medium", "low", "info"]


class SchemaRegistration(BaseModel):
    """A schema document to register as the next immutable version."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    schema_type: SchemaType
    description: str | None = Field(default=None, max_length=500)
    document: dict[str, Any]

    @field_validator("document")
    @classmethod
    def limit_document_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            encoded = json.dumps(value, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except ValueError as exc:
            raise ValueError("Schema documents must contain only finite JSON numbers.") from exc
        if len(encoded) > 1_000_000:
            raise ValueError("Schema documents must be 1 MB or smaller.")
        return value


class SchemaVersionSummary(BaseModel):
    """Metadata for a registered schema version."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    version: int
    schema_type: SchemaType
    description: str | None
    created_at: datetime


class SchemaVersionRead(SchemaVersionSummary):
    """Metadata and content for a registered schema version."""

    document: dict[str, Any]


class SchemaChange(BaseModel):
    """A field-level difference between two schema documents."""

    path: str
    change: ChangeKind
    compatibility: Compatibility
    severity: Severity
    before: Any = None
    after: Any = None


class SchemaDiffRead(BaseModel):
    """A deterministic schema comparison and its aggregate assessment."""

    name: str
    schema_type: SchemaType
    from_version: int
    to_version: int
    compatibility: Compatibility
    severity: Severity
    changes: list[SchemaChange]


class CIChangeCheck(BaseModel):
    """A before/after pair supplied by CI without creating a schema version."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    schema_type: SchemaType
    before: dict[str, Any]
    after: dict[str, Any]
    fail_on_review: bool = False


class CIChangeResult(BaseModel):
    """CI-friendly result for a contract change."""

    passed: bool
    exit_code: Literal[0, 1]
    diff: SchemaDiffRead
