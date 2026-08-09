"""personal api tokens

Revision ID: 3e9b7d5f1a40
Revises: 2d8a6c4e0f39
Create Date: 2026-08-09 11:20:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "3e9b7d5f1a40"
down_revision: str | Sequence[str] | None = "2d8a6c4e0f39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("auth_tokens") as batch:
        batch.add_column(sa.Column("name", sa.String(64), nullable=True))
        batch.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("auth_tokens") as batch:
        batch.drop_column("expires_at")
        batch.drop_column("name")
