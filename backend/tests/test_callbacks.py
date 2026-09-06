"""Tests for SMS delivery receipts."""

from app.config import settings
from app.models import Channel, Notification
from tests.conftest import get_site, make_alert


def test_delivery_receipt_updates_status(client, seeded_db, monkeypatch):
    """An SMS delivery receipt with the right token updates the notification's status."""
    monkeypatch.setattr(settings, "CALLBACK_TOKEN", "s3cret")
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site)
    note = Notification(alert_id=alert.id, site_id=site.id, channel=Channel.sms,
                        recipient="+237600000000", message="x", status="sent",
                        external_id="ATXid_1")
    seeded_db.add(note)
    seeded_db.commit()
    url = "/api/v1/callbacks/sms-delivery"
    body = "id=ATXid_1&status=Success"
    hdr = {"Content-Type": "application/x-www-form-urlencoded"}
    assert client.post(url + "?token=wrong", content=body, headers=hdr).status_code == 403
    assert client.post(url + "?token=s3cret", content=body, headers=hdr).status_code == 204
    seeded_db.refresh(note)
    assert note.status == "delivered"
