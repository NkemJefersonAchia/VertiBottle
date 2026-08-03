"""organisation_id on audit_log

Revision ID: d91f4a7c2e08
Revises: c7d3e0b6a215
Create Date: 2026-08-03 10:05:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d91f4a7c2e08"
down_revision: Union[str, Sequence[str], None] = "c7d3e0b6a215"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("audit_log") as batch:
        batch.add_column(sa.Column("organisation_id", sa.String(length=36), nullable=True))
        batch.create_index("ix_audit_log_organisation_id", ["organisation_id"])
    # Before organisations existed there was only ever one tenant, so every
    # historical entry belongs to it (if the install has one at all).
    op.execute(
        "UPDATE audit_log SET organisation_id = "
        "(SELECT id FROM organisations ORDER BY created_at LIMIT 1)"
    )


def downgrade() -> None:
    with op.batch_alter_table("audit_log") as batch:
        batch.drop_index("ix_audit_log_organisation_id")
        batch.drop_column("organisation_id")
