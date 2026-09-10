"""Tests for alert response times and trend warnings."""

from datetime import timedelta

from app.models import AlertState, Parameter, utcnow
from tests.conftest import auth, get_site, login, make_alert


def test_alert_stats(client, admin_token, seeded_db):
    """Alert analytics report the count, MTTA (raise to acknowledge) and MTTR (raise to resolve)
    in minutes.
    """
    site = get_site(seeded_db, "GSS Maroua")
    a = make_alert(seeded_db, site, state=AlertState.resolved)
    now = utcnow()
    a.raised_at = a.notified_at = now - timedelta(minutes=60)
    a.acknowledged_at = now - timedelta(minutes=50)
    a.resolved_at = now - timedelta(minutes=30)
    seeded_db.commit()
    (row,) = client.get("/api/v1/analytics/alerts", headers=auth(admin_token)).json()
    assert row["alerts"] == 1 and row["mtta_minutes"] == 10.0 and row["mttr_minutes"] == 30.0


def test_trends_flag_drift(client, admin_token, seeded_db):
    """A steady climb towards the top of the pH band is flagged as a warning."""
    from app.models import Parameter, Reading

    site = get_site(seeded_db, "GSS Maroua")
    lo, hi = site.band(Parameter.ph)
    now = utcnow()
    for i in range(5):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=hi - 0.05 * (5 - i),
                              ts=now - timedelta(minutes=100 - 20 * i)))
    seeded_db.commit()
    res = client.get(f"/api/v1/analytics/trends?site_id={site.id}", headers=auth(admin_token))
    ph = next(t for t in res.json() if t["parameter"] == "ph")
    assert ph["warning"] is True


def test_no_trend_from_minutes_of_data(client, admin_token, seeded_db):
    """A few minutes of data is too little to call a trend."""
    from app.models import Parameter, Reading

    site = get_site(seeded_db, "GSS Maroua")
    lo, hi = site.band(Parameter.ph)
    now = utcnow()
    for i in range(5):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=hi - 0.05 * (5 - i),
                              ts=now - timedelta(minutes=5 - i)))
    seeded_db.commit()
    res = client.get(f"/api/v1/analytics/trends?site_id={site.id}", headers=auth(admin_token))
    assert not any(t["warning"] for t in res.json())


def test_watches_do_not_count_as_alerts(client, admin_token, seeded_db):
    """Watches that were never raised are not counted."""
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site, state=AlertState.watch)
    assert client.get("/api/v1/analytics/alerts", headers=auth(admin_token)).json() == []


def test_unacknowledged_alerts_have_no_response_time(client, admin_token, seeded_db):
    """With no acknowledgement yet, MTTA and MTTR are null."""
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site, state=AlertState.notification_sent)
    (row,) = client.get("/api/v1/analytics/alerts", headers=auth(admin_token)).json()
    assert row["acknowledged"] == 0
    assert row["mtta_minutes"] is None and row["mttr_minutes"] is None


def test_busiest_site_comes_first(client, admin_token, seeded_db):
    """Sites with more alerts come first."""
    maroua, salak = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Salak")
    make_alert(seeded_db, maroua)
    for p in (Parameter.ph, Parameter.ec):
        make_alert(seeded_db, salak, parameter=p)
    rows = client.get("/api/v1/analytics/alerts", headers=auth(admin_token)).json()
    assert [r["site_name"] for r in rows][0] == salak.name
    assert [r["alerts"] for r in rows] == [2, 1]


def test_old_alerts_fall_outside_the_window(client, admin_token, seeded_db):
    """Alerts created before the window are left out."""
    site = get_site(seeded_db, "GSS Maroua")
    a = make_alert(seeded_db, site)
    a.created_at = utcnow() - timedelta(days=40)
    seeded_db.commit()
    assert client.get("/api/v1/analytics/alerts?days=30", headers=auth(admin_token)).json() == []
    assert len(client.get("/api/v1/analytics/alerts?days=60",
                          headers=auth(admin_token)).json()) == 1


def test_alert_stats_window_is_bounded(client, admin_token):
    """The window is 1 to 366 days."""
    for days in (0, 367):
        assert client.get(f"/api/v1/analytics/alerts?days={days}",
                          headers=auth(admin_token)).status_code == 422


def test_alert_stats_only_cover_own_organisation(client, seeded_db, other_org):
    """Another organisation sees none of this organisation's alerts."""
    make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    h = auth(login(client, "other_admin"))
    assert client.get("/api/v1/analytics/alerts", headers=h).json() == []


def test_trends_list_every_parameter(client, admin_token, seeded_db):
    """Trends come back for every parameter, empty where there is no data."""
    site = get_site(seeded_db, "GSS Maroua")
    rows = client.get(f"/api/v1/analytics/trends?site_id={site.id}",
                      headers=auth(admin_token)).json()
    assert {r["parameter"] for r in rows} == {p.value for p in Parameter}
    assert all(r["latest"] is None and r["warning"] is False for r in rows)


def test_flat_readings_give_no_warning(client, admin_token, seeded_db):
    """Steady readings have no slope worth warning about."""
    from app.models import Reading
    site = get_site(seeded_db, "GSS Maroua")
    now = utcnow()
    for i in range(5):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=6.0,
                              ts=now - timedelta(minutes=100 - 20 * i)))
    seeded_db.commit()
    res = client.get(f"/api/v1/analytics/trends?site_id={site.id}", headers=auth(admin_token))
    ph = next(t for t in res.json() if t["parameter"] == "ph")
    assert ph["latest"] == 6.0 and ph["warning"] is False


def test_trends_for_unknown_site_is_404(client, admin_token):
    """Trends for a site that does not exist are a 404."""
    assert client.get("/api/v1/analytics/trends?site_id=nope",
                      headers=auth(admin_token)).status_code == 404
