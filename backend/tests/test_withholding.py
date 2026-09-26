"""Tests for withholding periods after a plant treatment."""

from datetime import timedelta

from app.models import PlantIssue, utcnow


def test_safe_on_counts_from_the_treatment():
    """Seven days after spraying on the 1st, harvest from the 8th; no period means no wait."""
    sprayed = utcnow() - timedelta(days=2)
    issue = PlantIssue(treated_at=sprayed, withhold_days=7)
    assert issue.safe_on == sprayed.date() + timedelta(days=7)
    assert PlantIssue(treated_at=sprayed).safe_on is None
    assert PlantIssue(withhold_days=7).safe_on is None
