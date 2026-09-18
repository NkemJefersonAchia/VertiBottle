"""Tests for pausing a site's alerts."""

from app.models import Alert, Parameter, Reading
from app.rule_engine import evaluate
from tests.conftest import auth, get_site, login


def _bad(db, site):
    """Evaluate a pH 3.0 reading at the site."""
    node = site.sensor_nodes[0]
    r = Reading(site_id=site.id, node_id=node.id, parameter=Parameter.ph, value=3.0)
    db.add(r)
    db.flush()
    return evaluate(db, r, site)


def test_paused_site_starts_no_alerts(client, admin_token, seeded_db):
    """While a site is in maintenance mode a bad reading starts no alert, and once resumed the
    same reading does.
    """
    site = get_site(seeded_db, "GSS Maroua")
    assert client.post(f"/api/v1/sites/{site.id}/pause", headers=auth(admin_token),
                       json={"minutes": 60}).status_code == 200
    seeded_db.expire_all()
    assert site.alerts_paused
    assert _bad(seeded_db, site) is None
    assert seeded_db.query(Alert).filter_by(site_id=site.id, parameter=Parameter.ph).count() == 0
    client.delete(f"/api/v1/sites/{site.id}/pause", headers=auth(admin_token))
    seeded_db.expire_all()
    assert _bad(seeded_db, site) is not None


def test_operator_can_pause_and_resume(client, school_op_token, seeded_db):
    """Anyone at the site can pause and resume its alerts."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/pause", auth(school_op_token)
    res = client.post(url, headers=h, json={"minutes": 30})
    assert res.status_code == 200 and res.json()["alerts_paused_until"]
    assert client.delete(url, headers=h).status_code == 204


def test_pause_length_is_bounded(client, admin_token, seeded_db):
    """A pause lasts 5 minutes to 24 hours."""
    site = get_site(seeded_db, "GSS Maroua")
    for minutes in (4, 24 * 60 + 1):
        assert client.post(f"/api/v1/sites/{site.id}/pause", headers=auth(admin_token),
                           json={"minutes": minutes}).status_code == 422


def test_pause_and_resume_are_audited(client, admin_token, seeded_db):
    """Pausing and resuming each leave an audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/pause", auth(admin_token)
    client.post(url, headers=h, json={"minutes": 45})
    client.delete(url, headers=h)
    paused = client.get("/api/v1/admin/audit?action=alerts_paused", headers=h).json()
    resumed = client.get("/api/v1/admin/audit?action=alerts_resumed", headers=h).json()
    assert any("paused for 45 min" in e["detail"] for e in paused) and resumed


def test_pause_expires(seeded_db):
    """Once the pause time has passed, the site raises alerts again."""
    from datetime import timedelta

    from app.models import utcnow
    site = get_site(seeded_db, "GSS Maroua")
    site.alerts_paused_until = utcnow() - timedelta(minutes=1)
    seeded_db.flush()
    assert site.alerts_paused is False
    assert _bad(seeded_db, site) is not None


def test_other_organisation_cannot_pause(client, seeded_db, other_org):
    """Another organisation's admin cannot pause this site."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.post(f"/api/v1/sites/{site.id}/pause", headers=h,
                       json={"minutes": 30}).status_code == 404


def test_operator_cannot_pause_or_resume_another_site(client, school_op_token, seeded_db):
    """Operators may not silence, or un-silence, a site they are not assigned to."""
    url = f"/api/v1/sites/{get_site(seeded_db, 'Makabay').id}/pause"
    h = auth(school_op_token)
    assert client.post(url, json={"minutes": 30}, headers=h).status_code == 403
    assert client.delete(url, headers=h).status_code == 403
