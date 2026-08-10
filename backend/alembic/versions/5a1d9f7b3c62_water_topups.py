"""water top-ups

Revision ID: 5a1d9f7b3c62
Revises: 4f0c8e6a2b51
Create Date: 2026-08-10 10:40:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5a1d9f7b3c62"
down_revision: str | Sequence[str] | None = "4f0c8e6a2b51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "water_topups",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("litres", sa.Float(), nullable=False),
        sa.Column("topped_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_water_topups_site_id", "water_topups", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_water_topups_site_id", table_name="water_topups")
    op.drop_table("water_topups")
