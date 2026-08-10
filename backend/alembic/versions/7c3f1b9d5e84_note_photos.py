"""photos on handover notes

Revision ID: 7c3f1b9d5e84
Revises: 6b2e0a8c4d73
Create Date: 2026-08-10 16:10:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c3f1b9d5e84"
down_revision: str | Sequence[str] | None = "6b2e0a8c4d73"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("site_notes") as batch:
        batch.add_column(sa.Column("photo", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("site_notes") as batch:
        batch.drop_column("photo")
