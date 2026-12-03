"""add suggestion cache.

Revision ID: 8c4db8953920
Revises: d3f4b7a9c2e1
Create Date: 2026-11-18 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8c4db8953920"
down_revision: str | Sequence[str] | None = "d3f4b7a9c2e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "suggestion_cache",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sqlmodel.AutoString(), nullable=False),
        sa.Column("checksum", sqlmodel.AutoString(), nullable=False),
        sa.Column("extractor", sqlmodel.AutoString(), nullable=False),
        sa.Column("pages_key", sqlmodel.AutoString(), nullable=False),
        sa.Column("extraction_result", sa.JSON(), nullable=True),
        sa.Column("suggestions", sa.JSON(), nullable=True),
        sa.Column("source_workflow_id", sqlmodel.AutoString(), nullable=True),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "checksum",
            "extractor",
            "pages_key",
            name="uq_suggestion_cache_key",
        ),
    )


def downgrade() -> None:
    """Revert this revision."""
    op.drop_table("suggestion_cache")
