"""notification provider message id

Revision ID: 9d7a3b1c5f40
Revises: 8c6f2a0b4e39
Create Date: 2026-08-06 10:50:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9d7a3b1c5f40"
down_revision: str | Sequence[str] | None = "8c6f2a0b4e39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("external_id", sa.String(64), nullable=True))
        batch.create_index("ix_notifications_external_id", ["external_id"])


def downgrade() -> None:
    with op.batch_alter_table("notifications") as batch:
        batch.drop_index("ix_notifications_external_id")
        batch.drop_column("external_id")
