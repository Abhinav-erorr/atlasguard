"""Create schema registry tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_schema_registry"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create schema version storage and atomic version counters."""

    op.create_table(
        "schema_counters",
        sa.Column("name", sa.String(length=120), primary_key=True),
        sa.Column("last_version", sa.Integer(), nullable=False),
    )
    op.create_table(
        "schema_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema_type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "version", name="uq_schema_versions_name_version"),
        sa.CheckConstraint("version > 0", name="ck_schema_versions_positive_version"),
        sa.CheckConstraint(
            "schema_type IN ('openapi', 'json-schema')", name="ck_schema_versions_schema_type"
        ),
    )
    op.create_index("ix_schema_versions_name", "schema_versions", ["name"])


def downgrade() -> None:
    """Remove schema registry tables."""

    op.drop_index("ix_schema_versions_name", table_name="schema_versions")
    op.drop_table("schema_versions")
    op.drop_table("schema_counters")
