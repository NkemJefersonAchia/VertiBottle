"""actuator rules

Revision ID: f5d3a9b7c1a6
Revises: e4c2f8a6b095
Create Date: 2026-08-08 12:30:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f5d3a9b7c1a6"
down_revision: str | Sequence[str] | None = "e4c2f8a6b095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARAMETERS = ("ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light")


def upgrade() -> None:
    op.create_table(
        "actuator_rules",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("actuator_id", sa.String(length=36), sa.ForeignKey("actuators.id"),
                  nullable=False),
        sa.Column("parameter", sa.Enum(*PARAMETERS, name="parameter", create_type=False),
                  nullable=False),
        sa.Column("when", sa.String(length=4), nullable=False),
        sa.Column("turn_on", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_actuator_rules_actuator_id", "actuator_rules", ["actuator_id"])


def downgrade() -> None:
    op.drop_index("ix_actuator_rules_actuator_id", table_name="actuator_rules")
    op.drop_table("actuator_rules")
