"""Tests for webhook signing and delivery."""

import hashlib
import hmac

from app import webhooks
from app.models import Organisation
from tests.conftest import auth, login


def test_sign():
    """The signature is sha256= plus the hex HMAC of the body."""
    body = b'{"a":1}'
    assert webhooks.sign("k", body) == "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()


def test_register_and_emit(client, admin_token, seeded_db, monkeypatch):
    """Only HTTPS webhooks register, the secret is shown once, and events reach them."""
    sent = []
    monkeypatch.setattr(webhooks, "_deliver", lambda *a: sent.append(a))
    res = client.post("/api/v1/admin/webhooks", headers=auth(admin_token),
                      json={"url": "https://example.org/hook"})
    assert res.status_code == 201 and len(res.json()["secret"]) == 64
    assert client.post("/api/v1/admin/webhooks", headers=auth(admin_token),
                       json={"url": "http://insecure"}).status_code == 422
    org = seeded_db.query(Organisation).first()
    assert webhooks.emit(seeded_db, org.id, "alert.raised", {"x": 1}, background=False) == 1
    assert sent and sent[0][1] == "https://example.org/hook"


def test_webhooks_are_admin_only(client, coordinator_token):
    """Coordinators cannot list or add webhooks."""
    h = auth(coordinator_token)
    assert client.get("/api/v1/admin/webhooks", headers=h).status_code == 403
    assert client.post("/api/v1/admin/webhooks", headers=h,
                       json={"url": "https://example.org/x"}).status_code == 403


def test_listed_webhooks_hide_the_secret(client, admin_token):
    """After registration the secret is never shown again."""
    h = auth(admin_token)
    client.post("/api/v1/admin/webhooks", headers=h, json={"url": "https://example.org/a"})
    (hook,) = client.get("/api/v1/admin/webhooks", headers=h).json()
    assert "secret" not in hook and hook["active"] is True and hook["last_status"] is None


def test_each_webhook_gets_its_own_secret(client, admin_token):
    """Two webhooks get different 64-character secrets."""
    h = auth(admin_token)
    a = client.post("/api/v1/admin/webhooks", headers=h,
                    json={"url": "https://example.org/a"}).json()
    b = client.post("/api/v1/admin/webhooks", headers=h,
                    json={"url": "https://example.org/b"}).json()
    assert a["secret"] != b["secret"] and len(a["secret"]) == 64


def test_delete_webhook(client, admin_token):
    """A webhook can be deleted; deleting it again is a 404."""
    h = auth(admin_token)
    hook = client.post("/api/v1/admin/webhooks", headers=h,
                       json={"url": "https://example.org/a"}).json()
    assert client.delete(f"/api/v1/admin/webhooks/{hook['id']}", headers=h).status_code == 204
    assert client.delete(f"/api/v1/admin/webhooks/{hook['id']}", headers=h).status_code == 404
    assert client.get("/api/v1/admin/webhooks", headers=h).json() == []


def test_other_organisation_cannot_see_or_delete_webhooks(client, admin_token, other_org):
    """Webhooks belong to one organisation."""
    hook = client.post("/api/v1/admin/webhooks", headers=auth(admin_token),
                       json={"url": "https://example.org/a"}).json()
    h = auth(login(client, "other_admin"))
    assert client.get("/api/v1/admin/webhooks", headers=h).json() == []
    assert client.delete(f"/api/v1/admin/webhooks/{hook['id']}", headers=h).status_code == 404


def test_webhook_registration_is_audited(client, admin_token):
    """Adding a webhook leaves a webhook_added audit entry with its address."""
    h = auth(admin_token)
    client.post("/api/v1/admin/webhooks", headers=h, json={"url": "https://example.org/z"})
    res = client.get("/api/v1/admin/audit?action=webhook_added", headers=h)
    assert any(e["detail"] == "https://example.org/z" for e in res.json())


def test_webhook_url_length_is_bounded(client, admin_token):
    """Webhook addresses are at most 500 characters."""
    url = "https://example.org/" + "a" * 490
    assert client.post("/api/v1/admin/webhooks", headers=auth(admin_token),
                       json={"url": url}).status_code == 422


def test_inactive_webhooks_are_skipped(seeded_db, monkeypatch):
    """Webhooks switched off receive no events."""
    from app.models import Webhook
    org = seeded_db.query(Organisation).first()
    seeded_db.add(Webhook(organisation_id=org.id, url="https://example.org/off",
                          secret="s", active=False))
    seeded_db.flush()
    monkeypatch.setattr(webhooks, "_deliver", lambda *a: None)
    assert webhooks.emit(seeded_db, org.id, "alert.raised", {}, background=False) == 0


def test_event_body_has_event_time_and_data(seeded_db, monkeypatch):
    """The body carries the event name, a timestamp and the data."""
    import json

    from app.models import Webhook
    org = seeded_db.query(Organisation).first()
    seeded_db.add(Webhook(organisation_id=org.id, url="https://example.org/a", secret="s"))
    seeded_db.flush()
    bodies = []
    monkeypatch.setattr(webhooks, "_deliver", lambda hid, url, secret, body: bodies.append(body))
    webhooks.emit(seeded_db, org.id, "alert.raised", {"site": "Maroua"}, background=False)
    event = json.loads(bodies[0])
    assert event["event"] == "alert.raised" and event["data"] == {"site": "Maroua"}
    assert event["at"]


def test_delivery_records_the_http_status(SessionFactory, seeded_db, monkeypatch):
    """After delivery the webhook remembers the receiver's status, or 0 if it was unreachable."""
    import httpx

    from app import database
    from app.models import Webhook
    org = seeded_db.query(Organisation).first()
    hook = Webhook(organisation_id=org.id, url="https://example.org/a", secret="s")
    seeded_db.add(hook)
    seeded_db.commit()
    monkeypatch.setattr(database, "session_scope", lambda: SessionFactory())
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(202))
    webhooks._deliver(hook.id, hook.url, "s", b"{}")
    seeded_db.expire_all()
    assert seeded_db.get(Webhook, hook.id).last_status == 202

    def down(*a, **k):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(httpx, "post", down)
    webhooks._deliver(hook.id, hook.url, "s", b"{}")
    seeded_db.expire_all()
    assert seeded_db.get(Webhook, hook.id).last_status == 0


def test_signature_changes_with_the_secret():
    """Different secrets sign the same body differently."""
    assert webhooks.sign("a", b"{}") != webhooks.sign("b", b"{}")
