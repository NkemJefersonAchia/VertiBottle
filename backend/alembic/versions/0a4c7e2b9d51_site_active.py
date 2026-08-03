"""soft-delete flag on sites

Revision ID: 0a4c7e2b9d51
Revises: f6b2c4e8a913
Create Date: 2026-08-03 14:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0a4c7e2b9d51"
down_revision: Union[str, Sequence[str], None] = "f6b2c4e8a913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.add_column(sa.Column("active", sa.Boolean(), nullable=False,
                                   server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.drop_column("active")
