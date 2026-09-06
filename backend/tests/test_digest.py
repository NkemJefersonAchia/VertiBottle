"""Tests for the daily digest."""

from app import digest
from app.models import Organisation


def test_digest_lists_sites(seeded_db):
    """The digest starts with its title and lists the sites."""
    org = seeded_db.query(Organisation).first()
    text = digest.build_digest(seeded_db, org.id)
    assert text.startswith("VertiBottle daily summary")
    assert "GSS Maroua" in text
