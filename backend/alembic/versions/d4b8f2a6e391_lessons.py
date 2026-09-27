"""lessons and visits

Revision ID: d4b8f2a6e391
Revises: c3a9e5f72d18
Create Date: 2026-09-27 09:30:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d4b8f2a6e391"
down_revision: str | Sequence[str] | None = "c3a9e5f72d18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lessons",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("topic", sa.String(length=120), nullable=False),
        sa.Column("group_name", sa.String(length=64), nullable=True),
        sa.Column("learners", sa.Integer(), nullable=False),
        sa.Column("led_by", sa.String(length=120), nullable=True),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_lessons_site_id", "lessons", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_lessons_site_id", table_name="lessons")
    op.drop_table("lessons")
