"""Shared fixtures.

The whole suite runs against in-memory SQLite (StaticPool so every session
and every TestClient thread sees the same database). The app's lifespan is
deliberately NOT run: TestClient without a context manager skips it, which
keeps the Postgres connection, the seeding-on-boot and the background
simulator out of the tests. Seeding is done explicitly per fixture instead,
so each test starts from a known state — the same 5 sites / 4 crops / 8
users a fresh install gets.
"""

import os

# Must be set before app.config is imported. Real deployments keep the
# 200k-round default; the suite logs in hundreds of times and only needs
# the hashing to be correct, not slow.
os.environ.setdefault("PASSWORD_HASH_ITERATIONS", "1000")
os.environ.setdefault("WEATHER_ENABLED", "false")  # tests never call the internet
os.environ.setdefault("OVERVIEW_CACHE_SECONDS", "0")  # tests expect fresh overviews
os.environ.setdefault("NOTIFY_QUEUE", "false")  # deliver inline unless a test opts in

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Alert,
    AlertState,
    Base,
    Organisation,
    Parameter,
    Role,
    SensorNode,
    Site,
    SiteType,
    User,
    utcnow,
)
from app.security import hash_password  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture()
def engine():
    """A fresh in-memory SQLite database with every table, shared across threads."""
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def SessionFactory(engine):
    """Sessions bound to the test database."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db(SessionFactory):
    """An empty database session, closed after the test."""
    session = SessionFactory()
    yield session
    session.close()


@pytest.fixture()
def seeded_db(db):
    """A session with the pilot sites, crops and users loaded."""
    seed(db)
    return db


@pytest.fixture()
def client(SessionFactory, seeded_db):
    """TestClient wired to the seeded SQLite database."""

    def override_get_db():
        """Give each request its own session on the test database."""
        session = SessionFactory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, username, password="demo1234"):
    """Sign in and return the session token, failing the test if sign-in fails."""
    res = client.post("/api/v1/auth/login",
                      json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["token"]


def auth(token):
    """The Authorization header for a token."""
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_token(client):
    """A token for the admin user."""
    return login(client, "admin")


@pytest.fixture()
def coordinator_token(client):
    """A token for the coordinator."""
    return login(client, "coordinator")


@pytest.fixture()
def school_op_token(client):
    """A token for the school operator."""
    return login(client, "school_op")


@pytest.fixture()
def agronomist_token(client):
    """A token for the agronomist."""
    return login(client, "agronomist")


def get_site(db, name_fragment: str) -> Site:
    """The first site whose name contains the fragment."""
    return next(s for s in db.query(Site).all() if name_fragment in s.name)


def get_user(db, username: str) -> User:
    """The user with this username."""
    return db.query(User).filter_by(username=username).one()


def make_alert(db, site: Site, state=AlertState.notification_sent,
               parameter=Parameter.ph, trigger_value=4.8) -> Alert:
    """Insert an alert directly in a given lifecycle state, with the
    timestamp columns a real alert would have accumulated on the way."""
    lo, hi = site.band(parameter)
    now = utcnow()
    alert = Alert(
        site_id=site.id, parameter=parameter, state=state,
        trigger_value=trigger_value, band_min=lo, band_max=hi,
    )
    if state in (AlertState.alert_raised, AlertState.notification_sent,
                 AlertState.acknowledged, AlertState.resolved, AlertState.closed):
        alert.raised_at = now
    if state in (AlertState.notification_sent, AlertState.acknowledged,
                 AlertState.resolved, AlertState.closed):
        alert.notified_at = now
    if state in (AlertState.acknowledged, AlertState.resolved, AlertState.closed):
        alert.acknowledged_at = now
    if state in (AlertState.resolved, AlertState.closed):
        alert.resolved_at = now
    if state is AlertState.closed:
        alert.closed_at = now
    db.add(alert)
    db.commit()
    return alert


@pytest.fixture()
def other_org(seeded_db):
    """A second, unrelated organisation with one site and one user per
    role, for proving that tenants cannot see each other."""
    pilot_site = get_site(seeded_db, "GSS Maroua")
    org = Organisation(name="Other Farm Co")
    site = Site(name="Other Co Greenhouse", site_type=SiteType.community,
                location="Garoua", crop_profile=pilot_site.crop_profile,
                organisation=org)
    seeded_db.add_all([org, site, SensorNode(site=site)])
    for username, role, assigned in (("other_admin", Role.admin, None),
                                     ("other_coord", Role.coordinator, None),
                                     ("other_op", Role.school_operator, site)):
        seeded_db.add(User(username=username, password_hash=hash_password("demo1234"),
                           name=username, role=role, site=assigned,
                           phone=None, email=None, organisation=org))
    seeded_db.commit()
    return org


@pytest.fixture(autouse=True)
def calm_simulator(monkeypatch):
    """Deterministic simulation for every test. Random drift episodes made
    any test that ticks the simulator occasionally fail (an unexpected
    Watch or alert on some site). Tests about drift turn it back on
    explicitly with monkeypatch."""
    import random

    from app.config import settings

    random.seed(20260804)
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 0.0)
