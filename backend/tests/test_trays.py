"""Tests for the seedling nursery."""

from app.models import SeedTray, utcnow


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
