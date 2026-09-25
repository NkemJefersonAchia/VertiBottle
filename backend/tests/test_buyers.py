"""Tests for the buyer list."""

from datetime import timedelta

from app import season
from app.models import Sale, utcnow
from tests.conftest import get_site


def _site(db):
    """GSS Maroua with its seeded sales removed."""
    site = get_site(db, "GSS Maroua")
    db.query(Sale).filter_by(site_id=site.id).delete()
    db.commit()
    return site


def _sale(db, site, buyer, kg=1, amount=1000, age=1):
    """A sale some days ago."""
    db.add(Sale(site_id=site.id, crop_name="okra", buyer=buyer, quantity_kg=kg, amount=amount,
                sold_on=utcnow() - timedelta(days=age)))
    db.commit()


def test_sales_are_grouped_per_buyer(seeded_db):
    """Spellings of a name are one buyer; unnamed and old sales are left out."""
    site = _site(seeded_db)
    _sale(seeded_db, site, "Hotel Sahel", kg=2, amount=4000, age=3)
    _sale(seeded_db, site, "hotel sahel ", kg=1.5, amount=3000, age=1)
    _sale(seeded_db, site, "Mme Aissatou", amount=9000)
    _sale(seeded_db, site, None)
    _sale(seeded_db, site, "  ")
    _sale(seeded_db, site, "Old friend", age=400)
    rows = season.buyers(seeded_db, site, utcnow() - timedelta(days=180))
    assert [(b.name, b.sales, b.kg, b.spent) for b in rows] == [
        ("Mme Aissatou", 1, 1, 9000), ("Hotel Sahel", 2, 3.5, 7000)]
    assert (utcnow() - rows[1].last_bought).days == 1


def test_open_orders_are_shown(seeded_db):
    """A new customer with only an order is listed; delivered orders are already sales."""
    from app.models import Order
    site = _site(seeded_db)
    _sale(seeded_db, site, "Hotel Sahel")
    for buyer, status in (("New shop", "open"), ("hotel sahel", "open"), ("New shop", "delivered")):
        seeded_db.add(Order(site_id=site.id, buyer=buyer, crop_name="okra", quantity_kg=2,
                            amount=1, due_on=utcnow().date(), status=status))
    seeded_db.commit()
    rows = season.buyers(seeded_db, site, utcnow() - timedelta(days=180))
    assert [(b.name, b.sales, b.open_orders, b.open_kg) for b in rows] == [
        ("Hotel Sahel", 1, 1, 2), ("New shop", 0, 1, 2)]


def test_buyers_endpoint(client, school_op_token, other_org, seeded_db):
    """The list is per site and private to its organisation."""
    from tests.conftest import auth, login
    site = _site(seeded_db)
    _sale(seeded_db, site, "Hotel Sahel", amount=4000)
    url = f"/api/v1/sites/{site.id}/buyers?days=30"
    (row,) = client.get(url, headers=auth(school_op_token)).json()
    assert (row["name"], row["spent"], row["open_orders"]) == ("Hotel Sahel", 4000, 0)
    assert client.get(url, headers=auth(login(client, "other_admin"))).status_code == 404
