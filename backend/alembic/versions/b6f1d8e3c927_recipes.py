"""nutrient recipes

Revision ID: b6f1d8e3c927
Revises: a2e7c4d91b58
Create Date: 2026-09-26 09:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b6f1d8e3c927"
down_revision: str | Sequence[str] | None = "a2e7c4d91b58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recipes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("site_id", "name", name="uq_recipes_site_name"),
    )
    op.create_index("ix_recipes_site_id", "recipes", ["site_id"])
    op.create_table(
        "recipe_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("recipe_id", sa.String(length=36), sa.ForeignKey("recipes.id"),
                  nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product", sa.String(length=64), nullable=False),
        sa.Column("per_10_litres", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=8), nullable=False),
    )
    op.create_index("ix_recipe_items_recipe_id", "recipe_items", ["recipe_id"])


def downgrade() -> None:
    op.drop_index("ix_recipe_items_recipe_id", table_name="recipe_items")
    op.drop_table("recipe_items")
    op.drop_index("ix_recipes_site_id", table_name="recipes")
    op.drop_table("recipes")
