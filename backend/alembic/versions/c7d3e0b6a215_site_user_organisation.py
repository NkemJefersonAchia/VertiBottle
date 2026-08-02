"""attach sites and users to an organisation

Existing rows are moved into a default organisation so an upgraded install
looks exactly like a freshly seeded one.

Revision ID: c7d3e0b6a215
Revises: b52e8f1a9c33
Create Date: 2026-08-02 13:40:00

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7d3e0b6a215"
down_revision: Union[str, Sequence[str], None] = "b52e8f1a9c33"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_ORG_NAME = "VertiBottle Pilot Programme"  # keep in step with seed.py


def upgrade() -> None:
    for table in ("sites", "users"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("organisation_id", sa.String(length=36), nullable=True))

    conn = op.get_bind()
    has_rows = conn.execute(sa.text(
        "SELECT (SELECT COUNT(*) FROM sites) + (SELECT COUNT(*) FROM users)")).scalar()
    if has_rows:
        org_id = str(uuid.uuid4())
        conn.execute(
            sa.text("INSERT INTO organisations (id, name, created_at) VALUES (:id, :name, :ts)"),
            {"id": org_id, "name": DEFAULT_ORG_NAME, "ts": datetime.now(UTC)},
        )
        for table in ("sites", "users"):
            conn.execute(sa.text(f"UPDATE {table} SET organisation_id = :id"), {"id": org_id})

    for table in ("sites", "users"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("organisation_id", existing_type=sa.String(length=36),
                               nullable=False)
            batch.create_index(f"ix_{table}_organisation_id", ["organisation_id"])
            batch.create_foreign_key(f"fk_{table}_organisation_id", "organisations",
                                     ["organisation_id"], ["id"])


def downgrade() -> None:
    for table in ("users", "sites"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_organisation_id", type_="foreignkey")
            batch.drop_index(f"ix_{table}_organisation_id")
            batch.drop_column("organisation_id")
