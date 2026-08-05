"""hourly and daily reading rollups

Revision ID: 4e2b8c6d0a95
Revises: 3d1a7b5c9f84
Create Date: 2026-08-05 09:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4e2b8c6d0a95"
down_revision: Union[str, Sequence[str], None] = "3d1a7b5c9f84"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PARAMETERS = ("ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light")


def upgrade() -> None:
    op.create_table(
        "reading_rollups",
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("parameter", sa.Enum(*PARAMETERS, name="parameter",
                                       create_type=False), nullable=False),
        sa.Column("period", sa.String(length=4), nullable=False),
        sa.Column("bucket", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("min", sa.Float(), nullable=False),
        sa.Column("max", sa.Float(), nullable=False),
        sa.Column("mean", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"]),
        sa.PrimaryKeyConstraint("site_id", "parameter", "period", "bucket"),
    )


def downgrade() -> None:
    op.drop_table("reading_rollups")
