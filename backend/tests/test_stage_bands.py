"""Tests for growth-stage EC bands."""

from datetime import timedelta

from app.models import Batch, Parameter, utcnow
from tests.conftest import get_site


def test_ec_band_follows_the_youngest_batch(seeded_db):
    """The EC band is halved while the youngest batch is a seedling; other bands are unchanged."""
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.query(Batch).filter(Batch.site_id == site.id).delete()
    full = site.crop_profile.band(Parameter.ec)
    assert site.band(Parameter.ec) == full
    seeded_db.add(Batch(site_id=site.id, crop_name="lettuce", plants=40, days_to_harvest=40,
                        planted_on=utcnow() - timedelta(days=2)))
    seeded_db.flush()
    lo, hi = site.band(Parameter.ec)
    assert hi == round(full[1] * 0.5, 1)
    assert site.band(Parameter.ph) == site.crop_profile.band(Parameter.ph)
