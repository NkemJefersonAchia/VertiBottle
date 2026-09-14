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


def test_equal_start_and_end_means_no_window():
    """A window that starts and ends at the same hour is no window."""
    u = User(quiet_start=8, quiet_end=8)
    assert not any(in_quiet_hours(u, h) for h in range(24))


def test_half_set_window_is_ignored():
    """With only a start or only an end, no hour is quiet."""
    assert not in_quiet_hours(User(quiet_start=22), 23)
    assert not in_quiet_hours(User(quiet_end=6), 2)


def test_overnight_window_covers_the_right_hours():
    """22 to 6 is eight quiet hours."""
    u = User(quiet_start=22, quiet_end=6)
    assert [h for h in range(24) if in_quiet_hours(u, h)] == [0, 1, 2, 3, 4, 5, 22, 23]
