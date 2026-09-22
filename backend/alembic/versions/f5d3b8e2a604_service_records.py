"""service records

Revision ID: f5d3b8e2a604
Revises: e1c9a5b73f42
Create Date: 2026-09-22 16:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f5d3b8e2a604"
down_revision: str | Sequence[str] | None = "e1c9a5b73f42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "service_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("equipment_id", sa.String(length=36), sa.ForeignKey("equipment.id"),
                  nullable=False),
        sa.Column("work", sa.String(length=200), nullable=False),
        sa.Column("cost", sa.Integer(), nullable=True),
        sa.Column("done_on", sa.Date(), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_service_records_equipment_id", "service_records", ["equipment_id"])


def downgrade() -> None:
    op.drop_index("ix_service_records_equipment_id", table_name="service_records")
    op.drop_table("service_records")
