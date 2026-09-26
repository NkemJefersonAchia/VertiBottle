"""Tests for withholding periods after a plant treatment."""

from datetime import timedelta

from app.models import PlantIssue, utcnow
from tests.conftest import auth, get_site


def test_safe_on_counts_from_the_treatment():
    """Seven days after spraying on the 1st, harvest from the 8th; no period means no wait."""
    sprayed = utcnow() - timedelta(days=2)
    issue = PlantIssue(treated_at=sprayed, withhold_days=7)
    assert issue.safe_on == sprayed.date() + timedelta(days=7)
    assert PlantIssue(treated_at=sprayed).safe_on is None
    assert PlantIssue(withhold_days=7).safe_on is None


def _url(db, site="GSS Maroua"):
    """The site's issue log address."""
    return f"/api/v1/sites/{get_site(db, site).id}/issues"


def _spray(client, db, headers, days=7, site="GSS Maroua"):
    """Report aphids and spray them with a product that has a withholding period."""
    url = _url(db, site)
    issue = client.post(url, json={"kind": "pest", "name": "aphids", "severity": 2,
                                   "plants_affected": 10}, headers=headers).json()
    return client.post(f"{url}/{issue['id']}/treat", headers=headers,
                       json={"treatment": "pyrethrin", "withhold_days": days}).json()


def test_treatment_sets_the_safe_day(client, school_op_token, seeded_db):
    """The issue says from which day the produce is safe again."""
    out = _spray(client, seeded_db, auth(school_op_token))
    assert out["withhold_days"] == 7
    assert out["safe_on"] == str(utcnow().date() + timedelta(days=7))


def test_withholding_lists_running_periods(client, school_op_token, seeded_db):
    """Running periods are listed, longest first, even after the pests are resolved."""
    h = auth(school_op_token)
    _spray(client, seeded_db, h, days=3)
    long = _spray(client, seeded_db, h, days=14)
    _spray(client, seeded_db, h, days=0)
    client.post(f"{_url(seeded_db)}/{long['id']}/resolve", headers=h)
    rows = client.get(f"{_url(seeded_db)}/withholding", headers=h).json()
    assert [r["safe_on"] for r in rows] == [
        str(utcnow().date() + timedelta(days=d)) for d in (14, 3)]
    assert rows[0]["treatment"] == "pyrethrin"


def test_ended_period_is_not_listed(client, school_op_token, seeded_db):
    """Once the safe day arrives the site is clear."""
    h = auth(school_op_token)
    issue = _spray(client, seeded_db, h, days=2)
    row = seeded_db.get(PlantIssue, issue["id"])
    row.treated_at = utcnow() - timedelta(days=2)
    seeded_db.commit()
    assert client.get(f"{_url(seeded_db)}/withholding", headers=h).json() == []


def test_early_harvest_is_kept_but_flagged(client, school_op_token, admin_token, seeded_db):
    """The harvest is recorded, says until when it is unsafe, and leaves an audit entry."""
    h = auth(school_op_token)
    _spray(client, seeded_db, h, days=7)
    url = f"/api/v1/sites/{get_site(seeded_db, 'GSS Maroua').id}/harvests"
    res = client.post(url, json={"crop_name": "lettuce", "quantity_kg": 2}, headers=h)
    assert res.status_code == 201
    assert res.json()["unsafe_until"] == str(utcnow().date() + timedelta(days=7))
    (entry,) = client.get("/api/v1/admin/audit?action=harvest_in_withholding",
                          headers=auth(admin_token)).json()
    assert "pyrethrin" in entry["detail"]


def test_other_sites_and_earlier_harvests_are_clear(client, school_op_token, admin_token,
                                                    seeded_db):
    """A spray at one site says nothing about another, nor about produce picked before it."""
    _spray(client, seeded_db, auth(school_op_token), days=7)
    other = f"/api/v1/sites/{get_site(seeded_db, 'Makabay').id}/harvests"
    res = client.post(other, json={"crop_name": "amaranth", "quantity_kg": 1},
                      headers=auth(admin_token))
    assert res.json()["unsafe_until"] is None
    here = f"/api/v1/sites/{get_site(seeded_db, 'GSS Maroua').id}/harvests"
    before = str(utcnow() - timedelta(days=3))
    res = client.post(here, json={"crop_name": "lettuce", "quantity_kg": 1,
                                  "harvested_on": before}, headers=auth(school_op_token))
    assert res.json()["unsafe_until"] is None
