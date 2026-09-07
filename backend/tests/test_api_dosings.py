"""Tests for the dosing log."""

from tests.conftest import auth, get_site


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
