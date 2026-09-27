"""waste per harvest

Revision ID: e7c2a9b4f530
Revises: d4b8f2a6e391
Create Date: 2026-09-27 14:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7c2a9b4f530"
down_revision: str | Sequence[str] | None = "d4b8f2a6e391"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("harvests", sa.Column("waste_kg", sa.Float(), nullable=False,
                                        server_default="0"))


def downgrade() -> None:
    op.drop_column("harvests", "waste_kg")
