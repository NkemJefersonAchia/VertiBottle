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
