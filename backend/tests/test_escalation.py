"""Tests for escalating unacknowledged alerts."""

from datetime import timedelta

from app import maintenance
from app.config import settings
from app.models import AlertState, Notification, utcnow
from tests.conftest import get_site, make_alert


def test_unacknowledged_alert_escalates_once(seeded_db):
    """An alert left unacknowledged escalates once, not on every pass."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, state=AlertState.notification_sent)
    alert.notified_at = utcnow() - timedelta(seconds=settings.ESCALATE_AFTER_SECONDS + 5)
    seeded_db.commit()
    assert maintenance.escalate_unacknowledged(seeded_db) == 1
    assert maintenance.escalate_unacknowledged(seeded_db) == 0
    msgs = seeded_db.query(Notification).filter(Notification.message.like("ESCALATED%")).all()
    assert msgs


def test_escalation_comes_before_timeout():
    """Escalation is set to fire before the acknowledgement timeout."""
    assert settings.ESCALATE_AFTER_SECONDS < settings.ALERT_ACK_TIMEOUT_SECONDS


def test_escalation_can_be_switched_off(seeded_db, monkeypatch):
    """With ESCALATE_AFTER_SECONDS at 0 nothing escalates."""
    monkeypatch.setattr(settings, "ESCALATE_AFTER_SECONDS", 0)
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    alert.notified_at = utcnow() - timedelta(days=1)
    seeded_db.commit()
    assert maintenance.escalate_unacknowledged(seeded_db) == 0


def test_escalation_notifies_coordinators_and_admins(seeded_db):
    """Escalation puts a dashboard notice in front of each coordinator and admin."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site)
    alert.notified_at = utcnow() - timedelta(seconds=settings.ESCALATE_AFTER_SECONDS + 5)
    seeded_db.commit()
    maintenance.escalate_unacknowledged(seeded_db)
    notes = seeded_db.query(Notification).filter(
        Notification.message.like("ESCALATED%")).all()
    assert {"coordinator", "admin"} <= {n.recipient for n in notes}


def test_acknowledged_alert_does_not_escalate(seeded_db):
    """Alerts someone has acknowledged are not escalated."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                       state=AlertState.acknowledged)
    alert.notified_at = utcnow() - timedelta(days=1)
    seeded_db.commit()
    assert maintenance.escalate_unacknowledged(seeded_db) == 0
