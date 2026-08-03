"""per-site threshold overrides

Revision ID: e3a8b5d1f472
Revises: d91f4a7c2e08
Create Date: 2026-08-03 11:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3a8b5d1f472"
down_revision: Union[str, Sequence[str], None] = "d91f4a7c2e08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PARAMETERS = ("ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light")


def upgrade() -> None:
    op.create_table(
        "site_thresholds",
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("parameter", sa.Enum(*PARAMETERS, name="parameter",
                                       create_type=False), nullable=False),
        sa.Column("band_min", sa.Float(), nullable=False),
        sa.Column("band_max", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"]),
        sa.PrimaryKeyConstraint("site_id", "parameter"),
    )


def downgrade() -> None:
    op.drop_table("site_thresholds")
