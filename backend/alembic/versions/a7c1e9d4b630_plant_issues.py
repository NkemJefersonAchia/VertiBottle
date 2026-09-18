"""plant issue log

Revision ID: a7c1e9d4b630
Revises: 8d4a2c0e6f95
Create Date: 2026-09-18 15:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a7c1e9d4b630"
down_revision: str | Sequence[str] | None = "8d4a2c0e6f95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plant_issues",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("plants_affected", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("found_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reported_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("treatment", sa.String(length=200), nullable=True),
        sa.Column("treated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_plant_issues_site_id", "plant_issues", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_plant_issues_site_id", table_name="plant_issues")
    op.drop_table("plant_issues")
