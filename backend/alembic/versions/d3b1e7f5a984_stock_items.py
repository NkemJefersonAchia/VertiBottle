"""site stock items

Revision ID: d3b1e7f5a984
Revises: c2a0d6e4f873
Create Date: 2026-08-10 09:20:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d3b1e7f5a984"
down_revision: str | Sequence[str] | None = "c2a0d6e4f873"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("unit", sa.String(length=8), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("reorder_level", sa.Float(), nullable=False),
        sa.Column("low_flagged_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("site_id", "name", name="uq_stock_site_name"),
    )
    op.create_index("ix_stock_items_site_id", "stock_items", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_stock_items_site_id", table_name="stock_items")
    op.drop_table("stock_items")
