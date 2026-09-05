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
