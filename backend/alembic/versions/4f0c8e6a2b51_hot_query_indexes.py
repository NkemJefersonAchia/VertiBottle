"""indexes for hot queries

Revision ID: 4f0c8e6a2b51
Revises: 3e9b7d5f1a40
Create Date: 2026-08-09 14:40:00

"""
from collections.abc import Sequence

from alembic import op

revision: str = "4f0c8e6a2b51"
down_revision: str | Sequence[str] | None = "3e9b7d5f1a40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = [
    ("ix_alerts_site_state", "alerts", ["site_id", "state"]),
    ("ix_alerts_created_at", "alerts", ["created_at"]),
    ("ix_notifications_recipient_read", "notifications", ["recipient", "read"]),
    ("ix_notifications_alert_id", "notifications", ["alert_id"]),
    ("ix_tasks_open_due", "tasks", ["done", "due_on"]),
]


def upgrade() -> None:
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
