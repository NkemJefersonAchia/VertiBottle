"""equipment

Revision ID: e1c9a5b73f42
Revises: d8b2e6c94f17
Create Date: 2026-09-22 14:20:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e1c9a5b73f42"
down_revision: str | Sequence[str] | None = "d8b2e6c94f17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "equipment",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("fault", sa.String(length=200), nullable=True),
        sa.Column("service_every_days", sa.Integer(), nullable=True),
        sa.Column("serviced_on", sa.Date(), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_equipment_site_id", "equipment", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_equipment_site_id", table_name="equipment")
    op.drop_table("equipment")
