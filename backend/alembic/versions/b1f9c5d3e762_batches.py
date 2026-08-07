"""planting batches

Revision ID: b1f9c5d3e762
Revises: a0e8b4c2d651
Create Date: 2026-08-07 11:40:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b1f9c5d3e762"
down_revision: str | Sequence[str] | None = "a0e8b4c2d651"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "batches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("crop_name", sa.String(length=64), nullable=False),
        sa.Column("planted_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("plants", sa.Integer(), nullable=False),
        sa.Column("days_to_harvest", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_batches_site_id", "batches", ["site_id"])
    with op.batch_alter_table("harvests") as batch:
        batch.add_column(sa.Column("batch_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key("fk_harvests_batch_id", "batches", ["batch_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("harvests") as batch:
        batch.drop_constraint("fk_harvests_batch_id", type_="foreignkey")
        batch.drop_column("batch_id")
    op.drop_index("ix_batches_site_id", table_name="batches")
    op.drop_table("batches")
