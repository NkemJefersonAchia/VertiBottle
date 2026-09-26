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
