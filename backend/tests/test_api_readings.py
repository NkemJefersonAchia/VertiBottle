"""Black-box tests for the readings series (dashboard poll) and CSV export."""

from datetime import timedelta

from app.simulator import Simulator
from tests.conftest import auth, get_site


def test_series_shape_before_any_readings(client, school_op_token, seeded_db):
    """Before any reading the series still lists all seven parameters, each with no points."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings?site_id={site.id}", headers=auth(school_op_token))
    assert res.status_code == 200
    series = res.json()
    assert len(series) == 7  # always all parameters, even when empty
    for s in series:
        assert s["points"] == []
        assert s["latest"] is None and s["in_band"] is None
        assert s["band_min"] < s["band_max"]


def test_series_after_ticks(client, school_op_token, seeded_db):
    """After three simulator ticks each parameter has three points and a latest value."""
    sim = Simulator()
    for _ in range(3):
        sim.step(seeded_db)
    seeded_db.commit()
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings?site_id={site.id}&hours=24",
                     headers=auth(school_op_token))
    for s in res.json():
        assert len(s["points"]) == 3
        assert s["latest"] == s["points"][-1]["value"]
        assert isinstance(s["in_band"], bool)


def test_series_unknown_site_is_404(client, school_op_token):
    """Readings for a site that does not exist are a 404."""
    assert client.get("/api/v1/readings?site_id=nope",
                      headers=auth(school_op_token)).status_code == 404


def test_series_requires_site_id(client, school_op_token):
    """Readings need a site_id."""
    assert client.get("/api/v1/readings", headers=auth(school_op_token)).status_code == 422


def test_export_csv_for_agronomist(client, agronomist_token, seeded_db):
    """Agronomists can download readings as CSV."""
    Simulator().step(seeded_db)
    seeded_db.commit()
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/export.csv?site_id={site.id}",
                     headers=auth(agronomist_token))
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    lines = res.text.strip().splitlines()
    assert lines[0] == "timestamp_utc,site,parameter,value"
    assert len(lines) == 1 + 7  # one tick -> 7 readings


def test_export_csv_forbidden_for_operators(client, school_op_token, seeded_db):
    """Operators cannot download the readings CSV."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/export.csv?site_id={site.id}",
                     headers=auth(school_op_token))
    assert res.status_code == 403


def test_series_window_is_bounded(client, school_op_token, seeded_db):
    """The chart window is 1 to 168 hours."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(school_op_token)
    base = f"/api/v1/readings?site_id={site.id}"
    assert client.get(f"{base}&hours=168", headers=h).status_code == 200
    assert client.get(f"{base}&hours=169", headers=h).status_code == 422
    assert client.get(f"{base}&hours=0", headers=h).status_code == 422


def test_export_window_is_bounded(client, agronomist_token, seeded_db):
    """The CSV export covers 1 to 366 days."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(agronomist_token)
    base = f"/api/v1/readings/export.csv?site_id={site.id}"
    assert client.get(f"{base}&days=366", headers=h).status_code == 200
    assert client.get(f"{base}&days=367", headers=h).status_code == 422
    assert client.get(f"{base}&days=-5", headers=h).status_code == 422


def test_readings_and_export_of_another_organisation_are_404(client, other_org, seeded_db):
    """Another organisation's readings and export look missing."""
    from tests.conftest import login

    pilot_site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/readings?site_id={pilot_site.id}",
                      headers=h).status_code == 404
    assert client.get(f"/api/v1/readings/export.csv?site_id={pilot_site.id}",
                      headers=h).status_code == 404


def test_rollups_endpoint(client, admin_token, seeded_db):
    """Daily rollups are served once they have been built."""
    from app import rollups
    from app.models import utcnow

    Simulator().step(seeded_db)
    seeded_db.commit()
    rollups.roll_up_all(seeded_db, now=utcnow() + timedelta(days=2))
    seeded_db.commit()
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/rollups?site_id={site.id}&period=day",
                     headers=auth(admin_token))
    assert res.status_code == 200
    ph = next(s for s in res.json() if s["parameter"] == "ph")
    assert ph["points"][0]["count"] == 1
    assert client.get(f"/api/v1/readings/rollups?site_id={site.id}&period=week",
                      headers=auth(admin_token)).status_code == 422


def test_summary_endpoint(client, admin_token, seeded_db):
    """The summary gives count, min and max per parameter."""
    Simulator().step(seeded_db)
    seeded_db.commit()
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/summary?site_id={site.id}", headers=auth(admin_token))
    ph = next(s for s in res.json() if s["parameter"] == "ph")
    assert ph["count"] == 1 and ph["min"] == ph["max"]


def test_export_csv_header_and_file_name(client, agronomist_token, seeded_db):
    """The export starts with its header and is named after the site."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/export.csv?site_id={site.id}",
                     headers=auth(agronomist_token))
    assert res.text.splitlines()[0] == "timestamp_utc,site,parameter,value"
    assert f'{site.name.replace(" ", "_")}_readings.csv' in res.headers["content-disposition"]


def test_export_leaves_out_readings_before_the_window(client, agronomist_token, seeded_db):
    """Readings older than the export window are not included."""
    from app.models import Parameter, Reading, utcnow
    site = get_site(seeded_db, "GSS Maroua")
    for days in (1, 10):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=6.0,
                              ts=utcnow() - timedelta(days=days)))
    seeded_db.commit()
    res = client.get(f"/api/v1/readings/export.csv?site_id={site.id}&days=5",
                     headers=auth(agronomist_token))
    assert len(res.text.splitlines()) == 2


def test_export_is_oldest_first(client, agronomist_token, seeded_db):
    """Exported readings are in time order, oldest first."""
    from app.models import Parameter, Reading, utcnow
    site = get_site(seeded_db, "GSS Maroua")
    for hours, value in ((1, 6.3), (5, 6.1), (3, 6.2)):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=value,
                              ts=utcnow() - timedelta(hours=hours)))
    seeded_db.commit()
    lines = client.get(f"/api/v1/readings/export.csv?site_id={site.id}",
                       headers=auth(agronomist_token)).text.splitlines()[1:]
    assert [line.rsplit(",", 1)[1] for line in lines] == ["6.1", "6.2", "6.3"]


def test_summary_without_readings(client, admin_token, seeded_db):
    """With no readings the summary has a zero count and empty figures for every parameter."""
    site = get_site(seeded_db, "GSS Maroua")
    rows = client.get(f"/api/v1/readings/summary?site_id={site.id}",
                      headers=auth(admin_token)).json()
    assert len(rows) == 7 and all(r["count"] == 0 and r["mean"] is None for r in rows)


def test_summary_includes_the_band(client, admin_token, seeded_db):
    """Each summary row carries the site's band for comparison."""
    from app.models import Parameter
    site = get_site(seeded_db, "GSS Maroua")
    rows = client.get(f"/api/v1/readings/summary?site_id={site.id}",
                      headers=auth(admin_token)).json()
    ph = next(r for r in rows if r["parameter"] == "ph")
    assert (ph["band_min"], ph["band_max"]) == site.band(Parameter.ph)


def test_summary_mean(client, admin_token, seeded_db):
    """The summary averages the window's readings."""
    from app.models import Parameter, Reading, utcnow
    site = get_site(seeded_db, "GSS Maroua")
    for minutes, value in ((10, 5.8), (20, 6.2)):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=value,
                              ts=utcnow() - timedelta(minutes=minutes)))
    seeded_db.commit()
    rows = client.get(f"/api/v1/readings/summary?site_id={site.id}",
                      headers=auth(admin_token)).json()
    ph = next(r for r in rows if r["parameter"] == "ph")
    assert abs(ph["mean"] - 6.0) < 1e-9 and (ph["min"], ph["max"]) == (5.8, 6.2)


def test_rollups_period_must_be_hour_or_day(client, admin_token, seeded_db):
    """Rollups come by hour or by day only."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/readings/rollups?site_id={site.id}&period=week",
                     headers=auth(admin_token))
    assert res.status_code == 422


def test_coordinators_can_export(client, coordinator_token, seeded_db):
    """Coordinators may download the readings CSV."""
    site = get_site(seeded_db, "GSS Maroua")
    assert client.get(f"/api/v1/readings/export.csv?site_id={site.id}",
                      headers=auth(coordinator_token)).status_code == 200


def test_summary_window_is_bounded(client, admin_token, seeded_db):
    """The summary window is 1 to 168 hours."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/readings/summary?site_id={site.id}"
    for hours in (0, 169):
        assert client.get(f"{base}&hours={hours}",
                          headers=auth(admin_token)).status_code == 422
