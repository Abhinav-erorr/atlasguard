"""Schema registry persistence models."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SchemaCounter(Base):
    """Atomic per-name version counter for concurrent registrations."""

    __tablename__ = "schema_counters"

    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    last_version: Mapped[int] = mapped_column(Integer, nullable=False)


class SchemaVersion(Base):
    """An immutable registered schema document version."""

    __tablename__ = "schema_versions"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_schema_versions_name_version"),
        CheckConstraint("version > 0", name="ck_schema_versions_positive_version"),
        CheckConstraint(
            "schema_type IN ('openapi', 'json-schema')", name="ck_schema_versions_schema_type"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_type: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LineageEdge(Base):
    """A directed dependency between two registered schema assets."""

    __tablename__ = "lineage_edges"
    __table_args__ = (
        UniqueConstraint(
            "upstream_name",
            "downstream_name",
            name="uq_lineage_edges_upstream_downstream",
        ),
        CheckConstraint(
            "upstream_name <> downstream_name",
            name="ck_lineage_edges_distinct_schemas",
        ),
        CheckConstraint(
            "(upstream_field IS NULL) = (downstream_field IS NULL)",
            name="ck_lineage_edges_paired_field_mapping",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    upstream_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    downstream_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    upstream_field: Mapped[str | None] = mapped_column(String(500), nullable=True)
    downstream_field: Mapped[str | None] = mapped_column(String(500), nullable=True)
    relationship: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default="depends_on",
        server_default="depends_on",
    )
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
