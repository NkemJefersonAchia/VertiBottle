"""allow several sensor nodes per site

Revision ID: 1b8e5f3a7c62
Revises: 0a4c7e2b9d51
Create Date: 2026-08-04 11:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "1b8e5f3a7c62"
down_revision: Union[str, Sequence[str], None] = "0a4c7e2b9d51"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _nodes_table() -> sa.Table:
    """sensor_nodes as created in the initial schema, minus UNIQUE(site_id)."""
    return sa.Table(
        "sensor_nodes", sa.MetaData(),
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("site_id", sa.String(36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("connectivity", sa.String(16), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=True),
    )


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("sensor_nodes_site_id_key", "sensor_nodes", type_="unique")
        batch_kw = {}
    else:
        batch_kw = {"copy_from": _nodes_table(), "recreate": "always"}
    with op.batch_alter_table("sensor_nodes", **batch_kw) as batch:
        batch.add_column(sa.Column("label", sa.String(64), nullable=False,
                                   server_default="Main node"))
        batch.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                                   server_default=sa.func.now()))
        batch.create_index("ix_sensor_nodes_site_id", ["site_id"])


def downgrade() -> None:
    with op.batch_alter_table("sensor_nodes") as batch:
        batch.drop_index("ix_sensor_nodes_site_id")
        batch.drop_column("created_at")
        batch.drop_column("label")
        batch.create_unique_constraint("sensor_nodes_site_id_key", ["site_id"])
