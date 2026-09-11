"""Tests for the monthly site and network reports."""

from app.models import utcnow
from app.simulator import Simulator
from tests.conftest import auth, get_site, login


def test_monthly_report(client, admin_token, seeded_db):
    """The monthly report counts the month's readings, comes as CSV too, and rejects a malformed
    month.
    """
    Simulator().step(seeded_db)
    seeded_db.commit()
    site = get_site(seeded_db, "GSS Maroua")
    month = utcnow().strftime("%Y-%m")
    r = client.get(f"/api/v1/sites/{site.id}/report?month={month}", headers=auth(admin_token))
    assert r.status_code == 200
    assert next(c for c in r.json()["conditions"] if c["parameter"] == "ph")["readings"] == 1
    csv = client.get(f"/api/v1/sites/{site.id}/report.csv?month={month}",
                     headers=auth(admin_token))
    assert csv.text.startswith("site,")
    assert client.get(f"/api/v1/sites/{site.id}/report?month=Aug",
                      headers=auth(admin_token)).status_code == 422


def test_organisation_report_totals(client, admin_token, seeded_db):
    """The network report adds up every site's harvests."""
    site = get_site(seeded_db, "GSS Maroua")
    client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(admin_token),
                json={"crop_name": "lettuce", "quantity_kg": 5})
    month = utcnow().strftime("%Y-%m")
    r = client.get(f"/api/v1/report?month={month}", headers=auth(admin_token)).json()
    assert r["totals"]["harvested_kg"] == 5
    assert len(r["sites"]) >= 2


def test_empty_month_report(client, admin_token, seeded_db):
    """A month with no activity reports zeros and empty conditions."""
    site = get_site(seeded_db, "GSS Maroua")
    r = client.get(f"/api/v1/sites/{site.id}/report?month=2020-01",
                   headers=auth(admin_token)).json()
    assert r["alerts"] == 0 and r["harvested_kg"] == 0 and r["profit"] == 0
    assert all(c["readings"] == 0 and c["mean"] is None for c in r["conditions"])


def test_report_money_and_harvest(client, admin_token, seeded_db):
    """The report adds up the month's sales, costs and harvests."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/sales", headers=h,
                json={"crop_name": "lettuce", "quantity_kg": 3, "amount": 4500})
    client.post(f"{base}/costs", headers=h, json={"category": "seeds", "amount": 1500})
    client.post(f"{base}/harvests", headers=h, json={"crop_name": "lettuce", "quantity_kg": 3})
    month = utcnow().strftime("%Y-%m")
    r = client.get(f"{base}/report?month={month}", headers=h).json()
    assert (r["revenue"], r["costs"], r["profit"], r["harvested_kg"]) == (4500, 1500, 3000, 3)


def test_report_only_covers_its_month(client, admin_token, seeded_db):
    """Entries from another month are not counted."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/harvests", headers=h, json={
        "crop_name": "lettuce", "quantity_kg": 9, "harvested_on": "2025-12-31T23:00:00+00:00"})
    assert client.get(f"{base}/report?month=2026-01", headers=h).json()["harvested_kg"] == 0
    assert client.get(f"{base}/report?month=2025-12", headers=h).json()["harvested_kg"] == 9


def test_report_csv_is_an_attachment(client, admin_token, seeded_db):
    """The CSV downloads with the site and month in its file name."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/sites/{site.id}/report.csv?month=2026-03",
                     headers=auth(admin_token))
    assert res.headers["content-type"].startswith("text/csv")
    name = site.name.replace(" ", "_")
    assert f'filename="{name}_2026-03_report.csv"' in res.headers["content-disposition"]


def test_report_month_is_required(client, admin_token, seeded_db):
    """Asking for a report without a month is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    assert client.get(f"/api/v1/sites/{site.id}/report",
                      headers=auth(admin_token)).status_code == 422
    assert client.get("/api/v1/report", headers=auth(admin_token)).status_code == 422


def test_network_report_rejects_a_bad_month(client, admin_token):
    """The network report also rejects a malformed month."""
    assert client.get("/api/v1/report?month=March",
                      headers=auth(admin_token)).status_code == 422


def test_network_report_skips_inactive_sites(client, admin_token, seeded_db):
    """Deactivated sites are left out of the network report."""
    site = get_site(seeded_db, "Salak")
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=auth(admin_token))
    r = client.get("/api/v1/report?month=2026-01", headers=auth(admin_token)).json()
    assert site.name not in {s["site"] for s in r["sites"]} and len(r["sites"]) == 4


def test_other_organisation_cannot_read_the_report(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's report, and its own network
    report lists only its own site.
    """
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/report?month=2026-01",
                      headers=h).status_code == 404
    r = client.get("/api/v1/report?month=2026-01", headers=h).json()
    assert [s["site"] for s in r["sites"]] == ["Other Co Greenhouse"]


def test_december_report_ends_at_the_new_year(client, admin_token, seeded_db):
    """December runs to the start of January the next year."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/harvests", headers=h, json={
        "crop_name": "basil", "quantity_kg": 2, "harvested_on": "2026-12-31T22:00:00+00:00"})
    assert client.get(f"{base}/report?month=2026-12", headers=h).json()["harvested_kg"] == 2
