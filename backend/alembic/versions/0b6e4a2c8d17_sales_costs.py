"""sales and costs

Revision ID: 0b6e4a2c8d17
Revises: f5d3a9b7c1a6
Create Date: 2026-08-08 14:40:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0b6e4a2c8d17"
down_revision: str | Sequence[str] | None = "f5d3a9b7c1a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sales",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("crop_name", sa.String(length=64), nullable=False),
        sa.Column("quantity_kg", sa.Float(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("buyer", sa.String(length=120), nullable=True),
        sa.Column("sold_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_sales_site_id", "sales", ["site_id"])
    op.create_table(
        "costs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("spent_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_costs_site_id", "costs", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_costs_site_id", table_name="costs")
    op.drop_table("costs")
    op.drop_index("ix_sales_site_id", table_name="sales")
    op.drop_table("sales")
