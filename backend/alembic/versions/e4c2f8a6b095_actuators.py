"""actuators and node commands

Revision ID: e4c2f8a6b095
Revises: d3b1e7f5a984
Create Date: 2026-08-08 11:35:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e4c2f8a6b095"
down_revision: str | Sequence[str] | None = "d3b1e7f5a984"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "actuators",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("node_id", sa.String(length=36), sa.ForeignKey("sensor_nodes.id"),
                  nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.Integer(), nullable=False),
        sa.Column("state", sa.Boolean(), nullable=False),
        sa.Column("schedule_on", sa.Integer(), nullable=True),
        sa.Column("schedule_off", sa.Integer(), nullable=True),
        sa.Column("override_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_actuators_node_id", "actuators", ["node_id"])
    op.create_table(
        "commands",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("node_id", sa.String(length=36), sa.ForeignKey("sensor_nodes.id"),
                  nullable=False),
        sa.Column("actuator_id", sa.String(length=36), sa.ForeignKey("actuators.id"),
                  nullable=False),
        sa.Column("turn_on", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("issued_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_commands_node_id", "commands", ["node_id"])


def downgrade() -> None:
    op.drop_index("ix_commands_node_id", table_name="commands")
    op.drop_table("commands")
    op.drop_index("ix_actuators_node_id", table_name="actuators")
    op.drop_table("actuators")
