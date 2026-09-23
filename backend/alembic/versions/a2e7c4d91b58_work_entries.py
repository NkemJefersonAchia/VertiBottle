"""work entries

Revision ID: a2e7c4d91b58
Revises: f5d3b8e2a604
Create Date: 2026-09-23 10:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a2e7c4d91b58"
down_revision: str | Sequence[str] | None = "f5d3b8e2a604"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "work_entries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("worker", sa.String(length=120), nullable=False),
        sa.Column("job", sa.String(length=16), nullable=False),
        sa.Column("hours", sa.Float(), nullable=False),
        sa.Column("worked_on", sa.Date(), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_work_entries_site_id", "work_entries", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_work_entries_site_id", table_name="work_entries")
    op.drop_table("work_entries")
