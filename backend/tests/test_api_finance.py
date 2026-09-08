"""Tests for sales, costs and profit."""

from tests.conftest import auth, get_site, login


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


def test_unknown_cost_category_is_rejected(client, admin_token, seeded_db):
    """Costs must use one of the known categories."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/costs", headers=auth(admin_token),
                      json={"category": "holiday", "amount": 100})
    assert res.status_code == 422


def test_sale_may_be_free_but_cost_may_not(client, admin_token, seeded_db):
    """Produce given away is a sale of 0, but a cost must be more than 0."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    assert client.post(f"{base}/sales", headers=h, json={
        "crop_name": "lettuce", "quantity_kg": 2, "amount": 0}).status_code == 201
    assert client.post(f"{base}/costs", headers=h, json={
        "category": "other", "amount": 0}).status_code == 422


def test_old_entries_fall_outside_the_profit_window(client, admin_token, seeded_db):
    """Sales older than the window are left out of profit."""
    from datetime import timedelta

    from app.models import utcnow
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    old = (utcnow() - timedelta(days=40)).isoformat()
    client.post(f"{base}/sales", headers=h, json={
        "crop_name": "lettuce", "quantity_kg": 1, "amount": 1000, "sold_on": old})
    assert client.get(f"{base}/profit?days=30", headers=h).json()["revenue"] == 0
    assert client.get(f"{base}/profit?days=60", headers=h).json()["revenue"] == 1000


def test_profit_breaks_down_by_crop_and_category(client, admin_token, seeded_db):
    """Profit lists revenue per crop and costs per category."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    for crop, amount in (("lettuce", 3000), ("basil", 1000), ("lettuce", 2000)):
        client.post(f"{base}/sales", headers=h,
                    json={"crop_name": crop, "quantity_kg": 1, "amount": amount})
    client.post(f"{base}/costs", headers=h, json={"category": "power", "amount": 700})
    p = client.get(f"{base}/profit", headers=h).json()
    assert p["revenue_by_crop"] == {"lettuce": 5000, "basil": 1000}
    assert p["costs_by_category"] == {"power": 700}


def test_profit_window_is_bounded(client, admin_token, seeded_db):
    """The profit window is 1 to 3660 days."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/profit"
    assert client.get(f"{url}?days=0", headers=auth(admin_token)).status_code == 422
    assert client.get(f"{url}?days=3661", headers=auth(admin_token)).status_code == 422


def test_sale_is_audited(client, admin_token, seeded_db):
    """Each sale leaves a sale_recorded audit entry with the amount."""
    site = get_site(seeded_db, "GSS Maroua")
    client.post(f"/api/v1/sites/{site.id}/sales", headers=auth(admin_token),
                json={"crop_name": "spinach", "quantity_kg": 4, "amount": 6000})
    res = client.get("/api/v1/admin/audit?action=sale_recorded", headers=auth(admin_token))
    assert any("6000 XAF" in e["detail"] for e in res.json())


def test_other_organisation_cannot_see_finances(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's money."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    for path in ("sales", "costs", "profit"):
        assert client.get(f"/api/v1/sites/{site.id}/{path}", headers=h).status_code == 404
