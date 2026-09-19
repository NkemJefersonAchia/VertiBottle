"""plant losses per batch

Revision ID: b9e4d2f7a158
Revises: a7c1e9d4b630
Create Date: 2026-09-19 14:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b9e4d2f7a158"
down_revision: str | Sequence[str] | None = "a7c1e9d4b630"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plant_losses",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("batch_id", sa.String(length=36), sa.ForeignKey("batches.id"), nullable=False),
        sa.Column("plants", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=120), nullable=True),
        sa.Column("lost_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_plant_losses_batch_id", "plant_losses", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_plant_losses_batch_id", table_name="plant_losses")
    op.drop_table("plant_losses")
