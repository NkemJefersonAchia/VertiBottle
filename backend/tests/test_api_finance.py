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


def test_delete_sale_and_cost(client, admin_token, seeded_db):
    """Sales and costs can be deleted; an unknown entry is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    sale = client.post(f"{base}/sales", headers=h,
                       json={"crop_name": "basil", "quantity_kg": 1, "amount": 2000}).json()
    cost = client.post(f"{base}/costs", headers=h,
                       json={"category": "seeds", "amount": 500}).json()
    assert client.delete(f"{base}/sales/{sale['id']}", headers=h).status_code == 204
    assert client.delete(f"{base}/costs/{cost['id']}", headers=h).status_code == 204
    assert client.delete(f"{base}/costs/{cost['id']}", headers=h).status_code == 404
