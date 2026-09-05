"""Tests for probe calibration."""

from tests.conftest import auth, get_site


def test_record_calibration(client, admin_token, seeded_db):
    """A calibration is stored with its offset (reference minus measured) and listed for the
    node.
    """
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations"
    res = client.post(url, headers=auth(admin_token),
                      json={"parameter": "ph", "reference_value": 7.0, "measured_value": 6.85})
    assert res.status_code == 201 and res.json()["offset"] == 0.15
    assert len(client.get(url, headers=auth(admin_token)).json()) == 1
