"""Tests for the sowing plan."""


import pytest

from app import yields
from app.models import SeedTray
from tests.conftest import get_site


def test_germination_rate_prefers_the_site(seeded_db):
    """The site's own trays win; the network fills in crops the site has not counted."""
    site, other = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Makabay")
    for where, crop, seeds, up in ((site, "Okra ", 100, 50), (site, "okra", 100, 70),
                                   (other, "okra", 10, 10), (other, "basil", 10, 9),
                                   (site, "mint", 10, None)):
        seeded_db.add(SeedTray(site_id=where.id, crop_name=crop, seeds=seeds, germinated=up))
    seeded_db.commit()
    assert yields.germination_rates(seeded_db, site) == {
        "okra": pytest.approx(0.6), "basil": pytest.approx(0.9)}
