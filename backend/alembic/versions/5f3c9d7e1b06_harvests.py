"""harvest log

Revision ID: 5f3c9d7e1b06
Revises: 4e2b8c6d0a95
Create Date: 2026-08-05 11:05:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5f3c9d7e1b06"
down_revision: Union[str, Sequence[str], None] = "4e2b8c6d0a95"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "harvests",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("crop_name", sa.String(length=64), nullable=False),
        sa.Column("quantity_kg", sa.Float(), nullable=False),
        sa.Column("harvested_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_harvests_site_id", "harvests", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_harvests_site_id", table_name="harvests")
    op.drop_table("harvests")
