"""Tests for queued notification delivery."""

from app import notifier, providers
from app.config import settings
from app.models import Alert, Notification, Parameter
from tests.conftest import get_site


def test_queued_notifications_are_sent_later(seeded_db, monkeypatch):
    """With the queue on, nothing is sent during dispatch and the next pass sends everything
    queued.
    """
    sent = []
    monkeypatch.setattr(settings, "NOTIFY_QUEUE", True)
    monkeypatch.setattr(providers, "deliver_with_id",
                        lambda ch, to, msg, subject="": sent.append(to) or ("sent", "m1"))
    site = get_site(seeded_db, "GSS Maroua")
    for op in site.operators:
        op.phone = "+237670000002"
    alert = Alert(site_id=site.id, parameter=Parameter.ph, trigger_value=4.0,
                  band_min=5.5, band_max=6.5)
    seeded_db.add(alert)
    seeded_db.flush()
    notifier.dispatch(seeded_db, alert, site)
    seeded_db.flush()
    assert sent == []
    queued = seeded_db.query(Notification).filter_by(status="queued").count()
    assert queued > 0
    assert notifier.deliver_queued(seeded_db) == queued
    assert seeded_db.query(Notification).filter_by(status="queued").count() == 0
    assert sent
