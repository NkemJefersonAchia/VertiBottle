"""organisation-owned crop profiles

crop_name was unique across the whole install; it becomes unique per
organisation (built-in profiles have no organisation).

Revision ID: f6b2c4e8a913
Revises: e3a8b5d1f472
Create Date: 2026-08-03 13:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f6b2c4e8a913"
down_revision: Union[str, Sequence[str], None] = "e3a8b5d1f472"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BANDS = ("ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light")


def _crop_table(with_org: bool) -> sa.Table:
    cols = [sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("crop_name", sa.String(64), nullable=False)]
    for b in BANDS:
        cols += [sa.Column(f"{b}_min", sa.Float(), nullable=False),
                 sa.Column(f"{b}_max", sa.Float(), nullable=False)]
    if with_org:
        cols.append(sa.Column("organisation_id", sa.String(36), nullable=True))
    return sa.Table("crop_profiles", sa.MetaData(), *cols)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("crop_profiles_crop_name_key", "crop_profiles", type_="unique")
        batch_kw = {}
    else:
        # SQLite's original unique constraint has no name to drop; rebuild
        # the table from a definition that simply doesn't have it.
        batch_kw = {"copy_from": _crop_table(with_org=False), "recreate": "always"}
    with op.batch_alter_table("crop_profiles", **batch_kw) as batch:
        batch.add_column(sa.Column("organisation_id", sa.String(36), nullable=True))
        batch.create_index("ix_crop_profiles_organisation_id", ["organisation_id"])
        batch.create_foreign_key("fk_crop_profiles_organisation_id", "organisations",
                                 ["organisation_id"], ["id"])
        batch.create_unique_constraint("uq_crop_profiles_org_name",
                                       ["organisation_id", "crop_name"])


def downgrade() -> None:
    with op.batch_alter_table("crop_profiles") as batch:
        batch.drop_constraint("uq_crop_profiles_org_name", type_="unique")
        batch.drop_constraint("fk_crop_profiles_organisation_id", type_="foreignkey")
        batch.drop_index("ix_crop_profiles_organisation_id")
        batch.drop_column("organisation_id")
        batch.create_unique_constraint("crop_profiles_crop_name_key", ["crop_name"])
