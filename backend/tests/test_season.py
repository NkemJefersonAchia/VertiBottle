"""Tests for the season report."""

from datetime import timedelta

from app import season
from app.models import Harvest, utcnow
from tests.conftest import get_site


def _since(days=180):
    """The start of a season of some days, ending now."""
    return utcnow() - timedelta(days=days)


def _clean(db):
    """GSS Maroua with its seeded harvests and sales removed, so totals start at zero."""
    from app.models import Sale
    site = get_site(db, "GSS Maroua")
    db.query(Harvest).filter_by(site_id=site.id).delete()
    db.query(Sale).filter_by(site_id=site.id).delete()
    db.commit()
    return site


def test_harvest_is_added_up_per_crop(seeded_db):
    """Spellings of a crop are one crop; harvests before the season are left out."""
    site = _clean(seeded_db)
    for crop, kg, age in (("Okra", 2, 10), ("okra ", 3.5, 20), ("basil", 9, 5), ("okra", 50, 400)):
        seeded_db.add(Harvest(site_id=site.id, crop_name=crop, quantity_kg=kg,
                              harvested_on=utcnow() - timedelta(days=age)))
    seeded_db.commit()
    rows = season.crop_seasons(seeded_db, site, _since())
    assert [(r.crop_name, r.harvested_kg) for r in rows] == [("basil", 9), ("Okra", 5.5)]


def test_sales_are_added_up_per_crop(seeded_db):
    """A crop sold but not harvested this season still gets a row."""
    from app.models import Sale
    site = _clean(seeded_db)
    for kg, amount in ((2, 3000), (1.5, 2500)):
        seeded_db.add(Sale(site_id=site.id, crop_name="okra", quantity_kg=kg, amount=amount))
    seeded_db.commit()
    (row,) = season.crop_seasons(seeded_db, site, _since())
    assert (row.harvested_kg, row.sold_kg, row.revenue) == (0, 3.5, 5500)


def test_price_per_kg(seeded_db):
    """5500 XAF for 3.5 kg; a crop never sold has no price."""
    from app.models import Sale
    site = _clean(seeded_db)
    seeded_db.add(Sale(site_id=site.id, crop_name="okra", quantity_kg=3.5, amount=5500))
    seeded_db.add(Harvest(site_id=site.id, crop_name="basil", quantity_kg=1))
    seeded_db.commit()
    prices = {r.crop_name: r.price_per_kg for r in season.crop_seasons(seeded_db, site, _since())}
    assert prices == {"okra": 1571.4, "basil": None}


def test_plantings_and_losses(seeded_db):
    """Plants and losses of batches planted in the season are added up; older batches are not."""
    from app.models import Batch, PlantLoss
    site = _clean(seeded_db)
    for plants, lost, age in ((40, 4, 10), (60, 0, 20), (99, 9, 400)):
        b = Batch(site_id=site.id, crop_name="okra", plants=plants,
                  planted_on=utcnow() - timedelta(days=age))
        seeded_db.add(b)
        seeded_db.flush()
        if lost:
            seeded_db.add(PlantLoss(batch_id=b.id, plants=lost))
    seeded_db.commit()
    row = next(r for r in season.crop_seasons(seeded_db, site, _since()) if r.crop_name == "okra")
    assert (row.plants, row.plants_lost) == (100, 4)


def test_survival(seeded_db):
    """4 of 100 lost is 96% alive; with nothing planted there is no figure."""
    from app.models import Batch, PlantLoss
    site = _clean(seeded_db)
    b = Batch(site_id=site.id, crop_name="okra", plants=100)
    seeded_db.add(b)
    seeded_db.flush()
    seeded_db.add(PlantLoss(batch_id=b.id, plants=4))
    seeded_db.add(Harvest(site_id=site.id, crop_name="mint", quantity_kg=1))
    seeded_db.commit()
    rows = {r.crop_name: r.survival_percent for r in season.crop_seasons(seeded_db, site, _since())}
    assert rows["okra"] == 96.0 and rows["mint"] is None


def test_seeds_and_germination(seeded_db):
    """Germination is over counted trays only: an uncounted tray is not a failed one."""
    from app.models import SeedTray
    site = _clean(seeded_db)
    for seeds, up in ((50, 40), (50, None)):
        seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=seeds, germinated=up))
    seeded_db.commit()
    row = next(r for r in season.crop_seasons(seeded_db, site, _since()) if r.crop_name == "okra")
    assert (row.seeds, row.germination_percent) == (100, 80.0)


def test_grams_per_plant(seeded_db):
    """10 kg off 96 surviving plants is 104.2 g a plant."""
    from app.models import Batch, PlantLoss
    site = _clean(seeded_db)
    b = Batch(site_id=site.id, crop_name="okra", plants=100)
    seeded_db.add(b)
    seeded_db.flush()
    seeded_db.add(PlantLoss(batch_id=b.id, plants=4))
    seeded_db.add(Harvest(site_id=site.id, crop_name="okra", quantity_kg=10))
    seeded_db.commit()
    (row,) = season.crop_seasons(seeded_db, site, _since())
    assert row.grams_per_plant == 104.2


def test_crop_shown_as_typed(seeded_db):
    """A crop typed as "Okra" and "okra " is shown once, as "Okra"."""
    site = _clean(seeded_db)
    for name in ("okra ", "Okra"):
        seeded_db.add(Harvest(site_id=site.id, crop_name=name, quantity_kg=1))
    seeded_db.commit()
    assert [r.crop_name for r in season.crop_seasons(seeded_db, site, _since())] == ["Okra"]


def test_crop_report_endpoint(client, school_op_token, other_org, seeded_db):
    """The report is per site and private to its organisation."""
    from tests.conftest import auth, login
    site = _clean(seeded_db)
    seeded_db.add(Harvest(site_id=site.id, crop_name="okra", quantity_kg=4))
    seeded_db.commit()
    url = f"/api/v1/sites/{site.id}/report/crops?days=30"
    (row,) = client.get(url, headers=auth(school_op_token)).json()
    assert (row["crop_name"], row["harvested_kg"], row["price_per_kg"]) == ("okra", 4, None)
    assert client.get(url, headers=auth(login(client, "other_admin"))).status_code == 404
