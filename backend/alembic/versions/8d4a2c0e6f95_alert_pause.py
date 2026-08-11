"""site maintenance mode

Revision ID: 8d4a2c0e6f95
Revises: 7c3f1b9d5e84
Create Date: 2026-08-11 10:40:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8d4a2c0e6f95"
down_revision: str | Sequence[str] | None = "7c3f1b9d5e84"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.add_column(sa.Column("alerts_paused_until", sa.DateTime(timezone=True),
                                   nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.drop_column("alerts_paused_until")
