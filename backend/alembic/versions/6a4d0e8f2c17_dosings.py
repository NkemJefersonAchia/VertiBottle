"""nutrient dosing log

Revision ID: 6a4d0e8f2c17
Revises: 5f3c9d7e1b06
Create Date: 2026-08-05 11:50:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6a4d0e8f2c17"
down_revision: Union[str, Sequence[str], None] = "5f3c9d7e1b06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dosings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("product", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=8), nullable=False),
        sa.Column("dosed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_dosings_site_id", "dosings", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_dosings_site_id", table_name="dosings")
    op.drop_table("dosings")
