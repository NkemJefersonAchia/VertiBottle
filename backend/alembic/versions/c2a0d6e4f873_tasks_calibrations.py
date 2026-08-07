"""maintenance tasks and probe calibrations

Revision ID: c2a0d6e4f873
Revises: b1f9c5d3e762
Create Date: 2026-08-07 14:05:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c2a0d6e4f873"
down_revision: str | Sequence[str] | None = "b1f9c5d3e762"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARAMETERS = ("ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light")


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("every_days", sa.Integer(), nullable=True),
        sa.Column("due_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_to", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("last_done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_tasks_site_id", "tasks", ["site_id"])
    op.create_table(
        "calibrations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("node_id", sa.String(length=36), sa.ForeignKey("sensor_nodes.id"),
                  nullable=False),
        sa.Column("parameter", sa.Enum(*PARAMETERS, name="parameter", create_type=False),
                  nullable=False),
        sa.Column("reference_value", sa.Float(), nullable=False),
        sa.Column("measured_value", sa.Float(), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_calibrations_node_id", "calibrations", ["node_id"])


def downgrade() -> None:
    op.drop_index("ix_calibrations_node_id", table_name="calibrations")
    op.drop_table("calibrations")
    op.drop_index("ix_tasks_site_id", table_name="tasks")
    op.drop_table("tasks")
