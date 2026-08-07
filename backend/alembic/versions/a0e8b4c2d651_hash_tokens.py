"""store auth tokens hashed

Existing tokens were stored in plain text and cannot be converted (the
plain value is what clients hold), so they are dropped: everyone signs in
again once.

Revision ID: a0e8b4c2d651
Revises: 9d7a3b1c5f40
Create Date: 2026-08-07 11:10:00

"""
from collections.abc import Sequence

from alembic import op

revision: str = "a0e8b4c2d651"
down_revision: str | Sequence[str] | None = "9d7a3b1c5f40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM auth_tokens")


def downgrade() -> None:
    op.execute("DELETE FROM auth_tokens")
