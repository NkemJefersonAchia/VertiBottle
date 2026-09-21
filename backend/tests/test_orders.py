"""Tests for customer orders."""

from datetime import timedelta

from app.models import Order, utcnow


def test_overdue_starts_the_day_after():
    """An order due today still has time, and a delivered one is never overdue."""
    today = utcnow().date()
    assert not Order(status="open", due_on=today).overdue
    assert Order(status="open", due_on=today - timedelta(days=1)).overdue
    assert not Order(status="delivered", due_on=today - timedelta(days=1)).overdue
