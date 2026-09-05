"""Tests for sales, costs and profit."""

from tests.conftest import auth, get_site


def test_profit(client, admin_token, seeded_db):
    """Profit is sales minus costs, with the price per kg worked out per crop."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/sales", headers=h, json={"crop_name": "lettuce", "quantity_kg": 10,
                                                  "amount": 15000})
    client.post(f"{base}/costs", headers=h, json={"category": "nutrients", "amount": 4000})
    p = client.get(f"{base}/profit", headers=h).json()
    assert p["profit"] == 11000 and p["price_per_kg"]["lettuce"] == 1500.0
