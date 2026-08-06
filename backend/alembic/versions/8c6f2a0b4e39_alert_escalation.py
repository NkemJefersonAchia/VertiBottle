"""alert escalation timestamp

Revision ID: 8c6f2a0b4e39
Revises: 7b5e1f9a3d28
Create Date: 2026-08-06 09:10:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8c6f2a0b4e39"
down_revision: str | Sequence[str] | None = "7b5e1f9a3d28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("alerts") as batch:
        batch.add_column(sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("alerts") as batch:
        batch.drop_column("escalated_at")
