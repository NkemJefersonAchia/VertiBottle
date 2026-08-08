from tests.conftest import auth, get_site


def test_stock_add_adjust(client, admin_token, seeded_db):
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
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    client.post(f"/api/v1/sites/{site.id}/stock", headers=h,
                json={"name": "Part A", "unit": "l", "quantity": 2})
    client.post(f"/api/v1/sites/{site.id}/dosings", headers=h,
                json={"product": "Part A", "amount": 250, "unit": "ml"})
    (item,) = client.get(f"/api/v1/sites/{site.id}/stock", headers=h).json()
    assert item["quantity"] == 1.75
