"""site handover notes

Revision ID: 6b2e0a8c4d73
Revises: 5a1d9f7b3c62
Create Date: 2026-08-10 14:20:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "6b2e0a8c4d73"
down_revision: str | Sequence[str] | None = "5a1d9f7b3c62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "site_notes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("author_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_site_notes_site_id", "site_notes", ["site_id"])


def downgrade() -> None:
    op.drop_index("ix_site_notes_site_id", table_name="site_notes")
    op.drop_table("site_notes")
