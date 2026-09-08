"""Tests for the dosing log."""

from tests.conftest import auth, get_site, login


def test_record_and_list_dosing(client, admin_token, seeded_db):
    """A dose is recorded and listed for the site."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/dosings", auth(admin_token)
    res = client.post(url, headers=h, json={"product": "pH down", "amount": 5})
    assert res.status_code == 201 and res.json()["unit"] == "ml"
    assert len(client.get(url, headers=h).json()) == 1
    assert client.post(url, headers=h, json={"product": "x", "amount": 1,
                                             "unit": "cups"}).status_code == 422


def test_delete_dosing(client, admin_token, seeded_db):
    """A dose can be deleted, and deleting it again is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/dosings", auth(admin_token)
    dose = client.post(url, headers=h, json={"product": "Part B", "amount": 20}).json()
    assert client.delete(f"{url}/{dose['id']}", headers=h).status_code == 204
    assert client.delete(f"{url}/{dose['id']}", headers=h).status_code == 404


def test_dosing_amount_must_be_positive(client, admin_token, seeded_db):
    """A zero or negative dose is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/dosings"
    for amount in (0, -5):
        assert client.post(url, headers=auth(admin_token),
                           json={"product": "pH up", "amount": amount}).status_code == 422


def test_dosing_unknown_product_leaves_stock_alone(client, admin_token, seeded_db):
    """A dose of something not in stock is still recorded and changes no stock."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/stock", headers=h, json={"name": "Part A", "quantity": 500})
    assert client.post(f"{base}/dosings", headers=h,
                       json={"product": "Cal-Mag", "amount": 50}).status_code == 201
    assert client.get(f"{base}/stock", headers=h).json()[0]["quantity"] == 500


def test_dosing_in_incompatible_unit_is_not_deducted(client, admin_token, seeded_db):
    """A dose in grams is not taken off a stock item kept in millilitres."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/stock", headers=h, json={"name": "Part A", "quantity": 500})
    client.post(f"{base}/dosings", headers=h,
                json={"product": "Part A", "amount": 10, "unit": "g"})
    assert client.get(f"{base}/stock", headers=h).json()[0]["quantity"] == 500


def test_dosing_never_takes_stock_below_zero(client, admin_token, seeded_db):
    """Dosing more than is left empties the item instead of going negative."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}"
    client.post(f"{base}/stock", headers=h, json={"name": "Part A", "quantity": 100})
    client.post(f"{base}/dosings", headers=h, json={"product": "Part A", "amount": 250})
    assert client.get(f"{base}/stock", headers=h).json()[0]["quantity"] == 0


def test_dosing_is_audited(client, admin_token, seeded_db):
    """Each dose leaves a dosing_recorded audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    client.post(f"/api/v1/sites/{site.id}/dosings", headers=auth(admin_token),
                json={"product": "pH down", "amount": 3})
    res = client.get("/api/v1/admin/audit?action=dosing_recorded", headers=auth(admin_token))
    assert any("pH down" in e["detail"] for e in res.json())


def test_other_organisation_cannot_see_dosings(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's dosing log."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/dosings", headers=h).status_code == 404
