"""seed trays

Revision ID: c4f7a3e81d26
Revises: b9e4d2f7a158
Create Date: 2026-09-20 13:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c4f7a3e81d26"
down_revision: str | Sequence[str] | None = "b9e4d2f7a158"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "seed_trays",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("crop_name", sa.String(length=64), nullable=False),
        sa.Column("seeds", sa.Integer(), nullable=False),
        sa.Column("sown_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("days_to_transplant", sa.Integer(), nullable=False),
        sa.Column("germinated", sa.Integer(), nullable=True),
        sa.Column("transplanted", sa.Integer(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("sown_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_seed_trays_site_id", "seed_trays", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_seed_trays_site_id", table_name="seed_trays")
    op.drop_table("seed_trays")
