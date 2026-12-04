"""Add explicit schema lineage edges."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_lineage"
down_revision: str | None = "0001_schema_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the directed schema dependency table."""

    op.create_table(
        "lineage_edges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("upstream_name", sa.String(length=120), nullable=False),
        sa.Column("downstream_name", sa.String(length=120), nullable=False),
        sa.Column("upstream_field", sa.String(length=500), nullable=True),
        sa.Column("downstream_field", sa.String(length=500), nullable=True),
        sa.Column(
            "relationship",
            sa.String(length=80),
            server_default="depends_on",
            nullable=False,
        ),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "upstream_name <> downstream_name",
            name="ck_lineage_edges_distinct_schemas",
        ),
        sa.CheckConstraint(
            "(upstream_field IS NULL) = (downstream_field IS NULL)",
            name="ck_lineage_edges_paired_field_mapping",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "upstream_name",
            "downstream_name",
            name="uq_lineage_edges_upstream_downstream",
        ),
    )
    op.create_index("ix_lineage_edges_upstream_name", "lineage_edges", ["upstream_name"])
    op.create_index("ix_lineage_edges_downstream_name", "lineage_edges", ["downstream_name"])


def downgrade() -> None:
    """Remove schema dependency storage."""

    op.drop_index("ix_lineage_edges_downstream_name", table_name="lineage_edges")
    op.drop_index("ix_lineage_edges_upstream_name", table_name="lineage_edges")
    op.drop_table("lineage_edges")
