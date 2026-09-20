"""Tests for the seedling nursery."""

from app.models import SeedTray, utcnow
from tests.conftest import auth, get_site


def test_seedlings_left():
    """What came up minus what was planted out, and nothing before counting or after closing."""
    assert SeedTray(seeds=50, transplanted=0).seedlings_left == 0
    assert SeedTray(seeds=50, germinated=40, transplanted=15).seedlings_left == 25
    closed = SeedTray(seeds=50, germinated=40, transplanted=15, closed_at=utcnow())
    assert closed.seedlings_left == 0


def test_ready_on_counts_from_sowing():
    """A tray is ready its days_to_transplant after sowing."""
    now = utcnow()
    tray = SeedTray(sown_on=now, days_to_transplant=10)
    assert (tray.ready_on - now).days == 10


def _url(db, site="GSS Maroua"):
    """The site's nursery address."""
    return f"/api/v1/sites/{get_site(db, site).id}/trays"


def _sow(client, db, headers, **extra):
    """Sow 50 lettuce seeds and return the tray's address."""
    res = client.post(_url(db), json={"crop_name": "lettuce", "seeds": 50, **extra},
                      headers=headers)
    assert res.status_code == 201, res.text
    return f"{_url(db)}/{res.json()['id']}"


def test_sow_a_tray(client, school_op_token, seeded_db):
    """A new tray has not been counted, and nothing has been planted out."""
    res = client.post(_url(seeded_db), json={"crop_name": "lettuce", "seeds": 50},
                      headers=auth(school_op_token))
    tray = res.json()
    assert res.status_code == 201
    assert (tray["germinated"], tray["transplanted"], tray["seedlings_left"]) == (None, 0, 0)


def test_trays_are_listed_newest_first(client, school_op_token, seeded_db):
    """The most recently sown tray comes first, whatever order they were entered in."""
    h = auth(school_op_token)
    _sow(client, seeded_db, h, crop_name="basil", sown_on="2026-09-02T07:00:00Z")
    _sow(client, seeded_db, h, crop_name="okra", sown_on="2026-09-01T07:00:00Z")
    names = [x["crop_name"] for x in client.get(_url(seeded_db), headers=h).json()]
    assert names == ["basil", "okra"]
