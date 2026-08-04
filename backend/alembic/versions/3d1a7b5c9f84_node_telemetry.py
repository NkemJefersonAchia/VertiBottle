"""device telemetry on sensor nodes

Revision ID: 3d1a7b5c9f84
Revises: 2c9f6a4b8e73
Create Date: 2026-08-04 13:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3d1a7b5c9f84"
down_revision: Union[str, Sequence[str], None] = "2c9f6a4b8e73"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("sensor_nodes") as batch:
        batch.add_column(sa.Column("battery_pct", sa.Float(), nullable=True))
        batch.add_column(sa.Column("rssi_dbm", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("firmware", sa.String(32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sensor_nodes") as batch:
        batch.drop_column("firmware")
        batch.drop_column("rssi_dbm")
        batch.drop_column("battery_pct")
