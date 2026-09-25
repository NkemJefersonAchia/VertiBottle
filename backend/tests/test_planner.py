"""Tests for the sowing plan."""


from datetime import timedelta

import pytest

from app import planner, yields
from app.models import Batch, Harvest, Order, SeedTray, utcnow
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


def _weighed(db, site, crop="okra", plants=100, kg=10):
    """A harvested batch that sets the crop's yield (100 g a plant by default)."""
    batch = Batch(site_id=site.id, crop_name=crop, plants=plants, status="harvested",
                  days_to_harvest=30, planted_on=utcnow() - timedelta(days=60))
    db.add(batch)
    db.flush()
    db.add(Harvest(site_id=site.id, crop_name=crop, quantity_kg=kg, batch_id=batch.id))
    db.commit()


def _order(db, site, kg=5, days=90, crop="okra", **extra):
    """An open order due in some days."""
    order = Order(site_id=site.id, crop_name=crop, quantity_kg=kg, amount=1000,
                  due_on=utcnow().date() + timedelta(days=days), **{"buyer": "Hotel", **extra})
    db.add(order)
    db.commit()
    return order


def test_plants_needed_for_the_shortfall(seeded_db):
    """5 kg at 100 g a plant is 50 plants."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    order = _order(seeded_db, site)
    (row,) = planner.sowing_plan(seeded_db, site)
    assert (row.order_id, row.short_kg, row.plants) == (order.id, 5, 50)


def test_covered_orders_need_no_sowing(seeded_db):
    """Delivered orders and orders the growing crops cover are left out."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    seeded_db.add(Batch(site_id=site.id, crop_name="okra", plants=100, days_to_harvest=30))
    _order(seeded_db, site, kg=8)
    _order(seeded_db, site, status="delivered")
    seeded_db.commit()
    assert planner.sowing_plan(seeded_db, site) == []


def test_unknown_yield_gives_a_date_but_no_count(seeded_db):
    """With no weighed harvest of the crop the plan cannot count plants, but can still warn."""
    site = get_site(seeded_db, "GSS Maroua")
    _order(seeded_db, site, crop="mint")
    (row,) = planner.sowing_plan(seeded_db, site)
    assert (row.plants, row.seeds) == (None, None) and row.sow_by


def test_seeds_allow_for_germination(seeded_db):
    """50 plants at 80% germination is 63 seeds, rounded up."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=50, germinated=40,
                           closed_at=utcnow()))
    _order(seeded_db, site)
    (row,) = planner.sowing_plan(seeded_db, site)
    assert (row.plants, row.seeds) == (50, 63)


def test_sow_by_counts_back_from_the_due_date(seeded_db):
    """30 days to grow and 10 in the nursery: sow 40 days before the order is due."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=10, days_to_transplant=10,
                           closed_at=utcnow()))
    order = _order(seeded_db, site)
    (row,) = planner.sowing_plan(seeded_db, site)
    assert row.sow_by == order.due_on - timedelta(days=40)
    assert row.days_to_transplant == 10


def test_defaults_for_a_crop_never_grown_here(seeded_db):
    """Without a batch or tray of the crop, 45 days to grow and 14 in the nursery are assumed."""
    site = get_site(seeded_db, "GSS Maroua")
    order = _order(seeded_db, site, crop="mint")
    (row,) = planner.sowing_plan(seeded_db, site)
    assert row.sow_by == order.due_on - timedelta(days=59)


def test_late_sowing_is_flagged(seeded_db):
    """An order due in 20 days cannot be grown in time from seed, which is worth knowing."""
    site = get_site(seeded_db, "GSS Maroua")
    _order(seeded_db, site, days=20, buyer="soon")
    _order(seeded_db, site, days=200, buyer="later")
    rows = planner.sowing_plan(seeded_db, site)
    assert [(r.buyer, r.late) for r in rows] == [("soon", True), ("later", False)]


def test_nursery_seedlings_count(seeded_db):
    """30 seedlings in a tray leave 20 plants to sow for a 50-plant order; 60 leave none."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    tray = SeedTray(site_id=site.id, crop_name="okra", seeds=40, germinated=30)
    seeded_db.add(tray)
    _order(seeded_db, site)
    assert planner.sowing_plan(seeded_db, site)[0].plants == 20
    tray.germinated = 40
    seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=20))
    seeded_db.commit()
    assert planner.sowing_plan(seeded_db, site) == []


def test_plan_endpoint(client, school_op_token, other_org, seeded_db):
    """The plan is served per site, and not to other organisations."""
    from tests.conftest import auth, login
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    order = _order(seeded_db, site)
    url = f"/api/v1/sites/{site.id}/trays/plan"
    (row,) = client.get(url, headers=auth(school_op_token)).json()
    assert (row["order_id"], row["seeds"], row["late"]) == (order.id, 50, False)
    assert client.get(url, headers=auth(login(client, "other_admin"))).status_code == 404


def test_two_orders_to_sow_for(seeded_db):
    """Each order short of crop gets its own sowing."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    _order(seeded_db, site, days=90, buyer="first")
    _order(seeded_db, site, days=120, buyer="second", kg=2)
    rows = planner.sowing_plan(seeded_db, site)
    assert [(r.buyer, r.plants) for r in rows] == [("first", 50), ("second", 20)]


def test_young_seedlings_do_not_cover_a_rush_order(seeded_db):
    """A tray sown today cannot fill an order due in 20 days, but can fill a later one."""
    site = get_site(seeded_db, "GSS Maroua")
    _weighed(seeded_db, site)
    seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=50, germinated=50))
    _order(seeded_db, site, days=20, buyer="rush", kg=3)
    _order(seeded_db, site, days=90, buyer="later")
    rows = planner.sowing_plan(seeded_db, site)
    assert [(r.buyer, r.plants, r.late) for r in rows] == [("rush", 30, True)]
