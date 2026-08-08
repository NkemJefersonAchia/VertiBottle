"""site coordinates

Revision ID: 1c7f5b3d9e28
Revises: 0b6e4a2c8d17
Create Date: 2026-08-08 16:10:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "1c7f5b3d9e28"
down_revision: str | Sequence[str] | None = "0b6e4a2c8d17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.add_column(sa.Column("latitude", sa.Float(), nullable=True))
        batch.add_column(sa.Column("longitude", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.drop_column("longitude")
        batch.drop_column("latitude")
