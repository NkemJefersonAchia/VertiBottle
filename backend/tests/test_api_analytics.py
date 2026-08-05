from datetime import timedelta

from app.models import AlertState, utcnow
from tests.conftest import auth, get_site, make_alert


def test_alert_stats(client, admin_token, seeded_db):
    site = get_site(seeded_db, "GSS Maroua")
    a = make_alert(seeded_db, site, state=AlertState.resolved)
    now = utcnow()
    a.raised_at = a.notified_at = now - timedelta(minutes=60)
    a.acknowledged_at = now - timedelta(minutes=50)
    a.resolved_at = now - timedelta(minutes=30)
    seeded_db.commit()
    (row,) = client.get("/api/v1/analytics/alerts", headers=auth(admin_token)).json()
    assert row["alerts"] == 1 and row["mtta_minutes"] == 10.0 and row["mttr_minutes"] == 30.0
