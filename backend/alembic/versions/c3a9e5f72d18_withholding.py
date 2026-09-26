"""withholding period on plant treatments

Revision ID: c3a9e5f72d18
Revises: b6f1d8e3c927
Create Date: 2026-09-26 15:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3a9e5f72d18"
down_revision: str | Sequence[str] | None = "b6f1d8e3c927"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("plant_issues", sa.Column("withhold_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("plant_issues", "withhold_days")
