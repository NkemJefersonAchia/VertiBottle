"""The Alembic history must build exactly the schema the models declare.

The app calls create_all() on boot, so a model change without a migration
works locally and then breaks every existing deployment on `alembic
upgrade head`. This test catches that drift.
"""

from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from alembic import command
from app.models import Base

BACKEND = Path(__file__).resolve().parents[1]


def _alembic_config(connection) -> Config:
    """An Alembic config that runs on the given connection."""
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["connection"] = connection
    return cfg


def test_migrations_match_models(tmp_path):
    """Running every migration gives exactly the schema the models describe."""
    engine = create_engine(f"sqlite:///{tmp_path / 'migrated.db'}")
    with engine.begin() as conn:
        command.upgrade(_alembic_config(conn), "head")
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models and migrations disagree: {diff}"


def test_downgrade_to_base_and_back(tmp_path):
    """Every migration can be undone and redone."""
    engine = create_engine(f"sqlite:///{tmp_path / 'roundtrip.db'}")
    with engine.begin() as conn:
        cfg = _alembic_config(conn)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")


def test_existing_rows_are_backfilled_into_the_default_organisation(tmp_path):
    """Sites and users from before multi-tenancy end up in the default organisation."""
    from sqlalchemy import text

    engine = create_engine(f"sqlite:///{tmp_path / 'backfill.db'}")
    with engine.begin() as conn:
        cfg = _alembic_config(conn)
        command.upgrade(cfg, "b52e8f1a9c33")  # just before sites/users get an org
        conn.execute(text(
            "INSERT INTO crop_profiles VALUES ('c1','lettuce',5.5,6.5,800,1200,18,26,"
            "15,28,50,80,10,30,10000,40000)"))
        conn.execute(text(
            "INSERT INTO sites (id,name,site_type,location,verified,crop_profile_id) "
            "VALUES ('s1','Old Farm','school','Maroua',1,'c1')"))
        conn.execute(text(
            "INSERT INTO users (id,username,password_hash,name,role,language,"
            "preferred_channel,active,failed_logins) "
            "VALUES ('u1','old_admin','x','Old','admin','en','dashboard',1,0)"))
        command.upgrade(cfg, "head")

        orgs = conn.execute(text("SELECT id, name FROM organisations")).all()
        assert len(orgs) == 1 and orgs[0].name == "VertiBottle Pilot Programme"
        org_id = orgs[0].id
        assert conn.execute(text("SELECT organisation_id FROM sites")).scalar() == org_id
        assert conn.execute(text("SELECT organisation_id FROM users")).scalar() == org_id



_BAND_COLS = [f"{p}_{end}" for p in ("ph", "ec", "water_temp", "air_temp", "humidity",
                                     "water_level", "light") for end in ("min", "max")]
_INSERT_CROP = (f"INSERT INTO crop_profiles (id, crop_name, organisation_id, "
                f"{', '.join(_BAND_COLS)}) VALUES (:id, :name, :org, "
                f"{', '.join(['1'] * len(_BAND_COLS))})")


def test_crop_names_are_unique_per_organisation_after_upgrade(tmp_path):
    """After upgrading, two organisations may each have a crop with the same name."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    engine = create_engine(f"sqlite:///{tmp_path / 'crops.db'}")
    with engine.begin() as conn:
        command.upgrade(_alembic_config(conn), "head")
        for org in ("o1", "o2"):
            conn.execute(text("INSERT INTO organisations VALUES (:o, :o, CURRENT_TIMESTAMP)"),
                         {"o": org})
            # The same name in two organisations is fine...
            conn.execute(text(_INSERT_CROP), {"id": f"c-{org}", "name": "cassava", "org": org})
    # ...twice in one organisation is not.
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(_INSERT_CROP), {"id": "dup", "name": "cassava", "org": "o1"})
