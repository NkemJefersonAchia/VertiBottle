"""Tests for pausing a site's alerts."""

from app.models import Alert, Parameter, Reading
from app.rule_engine import evaluate
from tests.conftest import auth, get_site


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
