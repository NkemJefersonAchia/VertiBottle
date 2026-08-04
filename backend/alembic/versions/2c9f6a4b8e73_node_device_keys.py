"""device API keys on sensor nodes

Revision ID: 2c9f6a4b8e73
Revises: 1b8e5f3a7c62
Create Date: 2026-08-04 11:45:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2c9f6a4b8e73"
down_revision: Union[str, Sequence[str], None] = "1b8e5f3a7c62"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("sensor_nodes") as batch:
        batch.add_column(sa.Column("key_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("key_prefix", sa.String(12), nullable=True))
        batch.add_column(sa.Column("key_created_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_unique_constraint("uq_sensor_nodes_key_hash", ["key_hash"])


def downgrade() -> None:
    with op.batch_alter_table("sensor_nodes") as batch:
        batch.drop_constraint("uq_sensor_nodes_key_hash", type_="unique")
        batch.drop_column("key_created_at")
        batch.drop_column("key_prefix")
        batch.drop_column("key_hash")
