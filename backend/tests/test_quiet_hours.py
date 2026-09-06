"""Tests for quiet hours."""

from app.models import User
from app.notifier import in_quiet_hours


def test_quiet_window_same_day():
    """A window inside one day includes its start hour and excludes its end hour."""
    u = User(quiet_start=13, quiet_end=15)
    assert in_quiet_hours(u, 14) and not in_quiet_hours(u, 15)


def test_quiet_window_wraps_midnight():
    """A window like 22 to 6 wraps past midnight."""
    u = User(quiet_start=22, quiet_end=6)
    assert in_quiet_hours(u, 23) and in_quiet_hours(u, 2) and not in_quiet_hours(u, 12)


def test_no_window():
    """With no window set, no hour is quiet."""
    assert not in_quiet_hours(User(), 3)
