"""Tests for the equipment register."""

from datetime import timedelta

from app.models import Equipment, utcnow


def test_service_is_due_on_the_day():
    """A service every 30 days is due on day 30, not on day 29."""
    today = utcnow().date()
    item = Equipment(status="working", service_every_days=30)
    item.serviced_on = today - timedelta(days=29)
    assert not item.service_due
    item.serviced_on = today - timedelta(days=30)
    assert item.service_due and item.next_service_on == today


def test_no_interval_or_retired_is_never_due():
    """A tool without a service interval, and anything retired, never asks for attention."""
    long_ago = utcnow().date() - timedelta(days=900)
    assert not Equipment(status="working", serviced_on=long_ago).service_due
    assert not Equipment(status="retired", serviced_on=long_ago, service_every_days=30).service_due
