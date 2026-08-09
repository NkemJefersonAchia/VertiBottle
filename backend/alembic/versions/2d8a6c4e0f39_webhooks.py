"""webhooks

Revision ID: 2d8a6c4e0f39
Revises: 1c7f5b3d9e28
Create Date: 2026-08-09 10:50:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2d8a6c4e0f39"
down_revision: str | Sequence[str] | None = "1c7f5b3d9e28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webhooks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), sa.ForeignKey("organisations.id"),
                  nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("secret", sa.String(length=64), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_status", sa.Integer(), nullable=True),
    )
    op.create_index("ix_webhooks_organisation_id", "webhooks", ["organisation_id"])


def downgrade() -> None:
    op.drop_index("ix_webhooks_organisation_id", table_name="webhooks")
    op.drop_table("webhooks")
