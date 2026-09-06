"""Tests for the water log."""

from tests.conftest import auth, get_site


def test_water_log_and_litres_per_kg(client, admin_token, seeded_db):
    """Top-ups and harvests give litres per kg, and a top-up can be deleted."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}"
    assert client.post(f"{base}/water", headers=auth(admin_token),
                       json={"litres": 120}).status_code == 201
    client.post(f"{base}/harvests", headers=auth(admin_token),
                json={"crop_name": "lettuce", "quantity_kg": 8})
    summary = client.get(f"{base}/water/summary", headers=auth(admin_token)).json()
    assert summary["litres"] == 120 and summary["litres_per_kg"] == 15.0
    rows = client.get(f"{base}/water", headers=auth(admin_token)).json()
    assert client.delete(f"{base}/water/{rows[0]['id']}",
                         headers=auth(admin_token)).status_code == 204
