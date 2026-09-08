"""Tests for the harvest log and yields."""

from tests.conftest import auth, get_site


def test_record_list_and_delete_harvest(client, admin_token, seeded_db):
    """A harvest can be recorded, listed and deleted."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/harvests", auth(admin_token)
    res = client.post(url, headers=h, json={"crop_name": "Lettuce", "quantity_kg": 12.5})
    assert res.status_code == 201
    assert client.get(url, headers=h).json()[0]["quantity_kg"] == 12.5
    assert client.delete(f"{url}/{res.json()['id']}", headers=h).status_code == 204
    assert client.get(url, headers=h).json() == []


def test_harvest_validation(client, admin_token, seeded_db):
    """A negative harvest is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(admin_token),
                      json={"crop_name": "Lettuce", "quantity_kg": -1})
    assert res.status_code == 422


def test_harvest_for_unknown_batch_is_400(client, admin_token, seeded_db):
    """A harvest naming a batch that does not exist is a 400."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(admin_token),
                      json={"crop_name": "lettuce", "quantity_kg": 2, "batch_id": "nope"})
    assert res.status_code == 400
