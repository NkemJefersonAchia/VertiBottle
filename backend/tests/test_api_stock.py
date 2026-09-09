"""Tests for stock levels."""

from tests.conftest import auth, get_site


def test_stock_add_adjust(client, admin_token, seeded_db):
    """Stock can be added and used, and shows as low at the reorder level."""
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/stock"
    item = client.post(url, headers=h, json={"name": "pH down", "quantity": 500,
                                             "reorder_level": 100}).json()
    assert item["low"] is False
    item = client.post(f"{url}/{item['id']}/adjust", headers=h, json={"delta": -450}).json()
    assert item["quantity"] == 50 and item["low"] is True
    assert client.post(f"{url}/{item['id']}/adjust", headers=h,
                       json={"delta": -60}).status_code == 400
    assert client.post(url, headers=h, json={"name": "pH down"}).status_code == 409


def test_dosing_deducts_stock(client, admin_token, seeded_db):
    """A dose in ml is taken off a stock item kept in litres."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    client.post(f"/api/v1/sites/{site.id}/stock", headers=h,
                json={"name": "Part A", "unit": "l", "quantity": 2})
    client.post(f"/api/v1/sites/{site.id}/dosings", headers=h,
                json={"product": "Part A", "amount": 250, "unit": "ml"})
    (item,) = client.get(f"/api/v1/sites/{site.id}/stock", headers=h).json()
    assert item["quantity"] == 1.75


def test_low_stock_flagged_once(seeded_db):
    """A low item is flagged once, not on every pass."""
    from app import maintenance
    from app.models import StockItem

    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(StockItem(site_id=site.id, name="Seeds", unit="pcs", quantity=5,
                            reorder_level=10))
    seeded_db.commit()
    assert maintenance.flag_low_stock(seeded_db) == 1
    assert maintenance.flag_low_stock(seeded_db) == 0


def test_cannot_take_out_more_than_in_stock(client, admin_token, seeded_db):
    """Taking out more than is left is a 400 and leaves the quantity unchanged."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    item = client.post(url, headers=h, json={"name": "Seeds", "unit": "pcs",
                                             "quantity": 10}).json()
    res = client.post(f"{url}/{item['id']}/adjust", headers=h, json={"delta": -11})
    assert res.status_code == 400
    assert client.get(url, headers=h).json()[0]["quantity"] == 10


def test_duplicate_stock_name_is_409(client, admin_token, seeded_db):
    """Two items with the same name at one site is a 409."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    assert client.post(url, headers=h, json={"name": "Part A"}).status_code == 201
    assert client.post(url, headers=h, json={"name": "Part A"}).status_code == 409


def test_adjustment_is_audited_with_reason(client, admin_token, seeded_db):
    """An adjustment is audited with its change and reason."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    item = client.post(url, headers=h, json={"name": "Part B", "quantity": 1000}).json()
    client.post(f"{url}/{item['id']}/adjust", headers=h,
                json={"delta": -200, "reason": "spilled"})
    res = client.get("/api/v1/admin/audit?action=stock_adjusted", headers=h)
    assert any("-200 ml (spilled)" in e["detail"] for e in res.json())


def test_restocking_clears_the_low_flag(client, admin_token, seeded_db):
    """Restocking above the reorder level lets the item be flagged again next time."""
    from app import maintenance
    from app.models import StockItem
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    item = client.post(url, headers=h, json={"name": "Seeds", "unit": "pcs", "quantity": 5,
                                             "reorder_level": 10}).json()
    assert maintenance.flag_low_stock(seeded_db) == 1
    seeded_db.commit()
    client.post(f"{url}/{item['id']}/adjust", headers=h, json={"delta": 50})
    seeded_db.expire_all()
    assert seeded_db.get(StockItem, item["id"]).low_flagged_at is None


def test_delete_stock_item(client, admin_token, seeded_db):
    """A stock item can be deleted; an unknown one is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    item = client.post(url, headers=h, json={"name": "Rockwool"}).json()
    assert client.delete(f"{url}/{item['id']}", headers=h).status_code == 204
    assert client.delete(f"{url}/{item['id']}", headers=h).status_code == 404


def test_stock_is_listed_by_name(client, admin_token, seeded_db):
    """Stock is listed alphabetically."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/stock", auth(admin_token)
    for name in ("Seeds", "Part B", "Part A"):
        client.post(url, headers=h, json={"name": name})
    assert [i["name"] for i in client.get(url, headers=h).json()] == ["Part A", "Part B",
                                                                       "Seeds"]


def test_stock_unit_and_quantity_validation(client, admin_token, seeded_db):
    """Unknown units and negative quantities are a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/stock"
    for bad in ({"unit": "cups"}, {"quantity": -1}, {"reorder_level": -1}):
        assert client.post(url, headers=auth(admin_token),
                           json={"name": "X", **bad}).status_code == 422
