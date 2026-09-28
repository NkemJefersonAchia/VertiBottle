"""Tests for expected yields and the harvest forecast."""

from datetime import timedelta

import pytest

from app import yields
from app.models import Batch, Harvest, PlantLoss, utcnow
from tests.conftest import auth, get_site


def _batch(db, site, crop="lettuce", plants=100, kg=None, lost=0, age=10, days=45,
           status="harvested"):
    """A batch at the site, with its harvest and losses when given."""
    batch = Batch(site_id=site.id, crop_name=crop, plants=plants, status=status,
                  planted_on=utcnow() - timedelta(days=age), days_to_harvest=days)
    db.add(batch)
    db.flush()
    if kg is not None:
        db.add(Harvest(site_id=site.id, crop_name=crop, quantity_kg=kg, batch_id=batch.id))
    if lost:
        db.add(PlantLoss(batch_id=batch.id, plants=lost))
    db.commit()
    return batch


def test_yield_is_per_surviving_plant(seeded_db):
    """Lost plants gave nothing, so they do not drag the yield of the others down."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, plants=100, lost=20, kg=8)
    assert yields.grams_per_plant(seeded_db, [site.id]) == {"lettuce": pytest.approx(100)}


def test_yield_is_weighted_by_plants(seeded_db):
    """Two batches are added up, not averaged; the crop's spelling does not split them."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, crop="Lettuce ", plants=300, kg=30)
    _batch(seeded_db, site, crop="lettuce", plants=100, kg=2)
    assert yields.grams_per_plant(seeded_db, [site.id]) == {"lettuce": pytest.approx(80)}


def test_only_weighed_finished_batches_count(seeded_db):
    """A batch still being picked, or never weighed, says nothing about the final yield."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site)
    _batch(seeded_db, site, kg=1, status="growing")
    assert yields.grams_per_plant(seeded_db, [site.id]) == {}


def test_forecast_uses_the_plants_still_alive(seeded_db):
    """90 living plants at 100 g each should give 9 kg."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, plants=100, kg=10)
    growing = _batch(seeded_db, site, plants=100, lost=10, status="growing")
    (f,) = yields.forecast(seeded_db, site)
    assert (f.batch_id, f.plants_alive, f.expected_kg) == (growing.id, 90, 9.0)


def test_picked_produce_is_not_forecast_again(seeded_db):
    """A batch half picked has the rest to come; one that beat its forecast has nothing."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, plants=100, kg=10)
    _batch(seeded_db, site, plants=100, kg=4, status="growing", age=20)
    _batch(seeded_db, site, plants=100, kg=12, status="growing", age=10)
    assert [f.expected_kg for f in yields.forecast(seeded_db, site)] == [6.0, 0]


def test_forecast_falls_back_to_other_sites(seeded_db):
    """A crop new to the site uses the network's yield until the site has its own."""
    site, other = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Makabay")
    _batch(seeded_db, other, plants=100, kg=5)
    _batch(seeded_db, site, plants=100, status="growing")
    assert yields.forecast(seeded_db, site)[0].expected_kg == 5.0
    _batch(seeded_db, site, plants=100, kg=10)
    assert yields.forecast(seeded_db, site)[0].expected_kg == 10.0


def test_forecast_endpoint(client, school_op_token, seeded_db):
    """Batches come soonest first, with no weight for a crop nobody has weighed."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, plants=100, kg=10)
    _batch(seeded_db, site, plants=50, status="growing", age=5)
    _batch(seeded_db, site, crop="okra", plants=50, status="growing", age=30)
    rows = client.get(f"/api/v1/sites/{site.id}/batches/forecast",
                      headers=auth(school_op_token)).json()
    assert [(r["crop_name"], r["expected_kg"]) for r in rows] == [("okra", None), ("lettuce", 5.0)]


def _order(order_id, kg, days, crop="lettuce"):
    """An open order due in some days."""
    from app.models import Order
    return Order(id=order_id, crop_name=crop, quantity_kg=kg,
                 due_on=utcnow().date() + timedelta(days=days))


def _coming(kg, days, crop="lettuce"):
    """A batch expected to give kg in some days."""
    return yields.Forecast(batch_id="b", crop_name=crop, plants_alive=1, grams_per_plant=None,
                           expected_on=utcnow() + timedelta(days=days), expected_kg=kg)


def test_earlier_orders_are_filled_first():
    """10 kg covers the first 6 kg order and leaves 4 for the second."""
    orders = [_order("late", 6, 9), _order("early", 6, 5)]
    assert yields.shortfall(orders, [_coming(10, 3)]) == {"early": 0, "late": 2}


def test_crop_must_be_ready_by_the_due_date():
    """A batch due after the order cannot fill it, and other crops never count."""
    crops = [_coming(10, 8), _coming(10, 1, crop="okra")]
    assert yields.shortfall([_order("a", 4, 5)], crops) == {"a": 4}
    assert yields.shortfall([_order("a", 4, 8)], crops) == {"a": 0}


def test_unknown_yield_gives_no_answer():
    """Saying nothing is better than a false alarm or a false promise."""
    assert yields.shortfall([_order("a", 4, 5)], [_coming(None, 1)]) == {"a": None}


def test_shortfall_is_capped_at_the_order():
    """With nothing growing, each order is short by its own weight, not by the total."""
    orders = [_order("a", 4, 5), _order("b", 3, 6)]
    assert yields.shortfall(orders, []) == {"a": 4, "b": 3}


def test_waste_is_not_counted_as_yield(seeded_db):
    """10 kg picked with 2 kg thrown away is 80 g of usable produce a plant."""
    site = get_site(seeded_db, "GSS Maroua")
    b = _batch(seeded_db, site, plants=100, kg=10)
    seeded_db.query(Harvest).filter_by(batch_id=b.id).one().waste_kg = 2
    seeded_db.commit()
    assert yields.grams_per_plant(seeded_db, [site.id]) == {"lettuce": pytest.approx(80)}


def test_waste_does_not_count_as_picked(seeded_db):
    """Half of 4 kg picked was thrown away, so 8 kg of the 10 expected are still to come."""
    site = get_site(seeded_db, "GSS Maroua")
    _batch(seeded_db, site, plants=100, kg=10)
    growing = _batch(seeded_db, site, plants=100, kg=4, status="growing")
    seeded_db.query(Harvest).filter_by(batch_id=growing.id).one().waste_kg = 2
    seeded_db.commit()
    assert yields.forecast(seeded_db, site)[0].expected_kg == 8.0
