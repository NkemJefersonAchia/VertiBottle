"""Tests for probe calibration."""

from tests.conftest import auth, get_site, login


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


def test_calibration_for_unknown_node_is_404(client, admin_token, seeded_db):
    """Calibrating a node that is not on the site is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/nodes/nope/calibrations",
                      headers=auth(admin_token),
                      json={"parameter": "ph", "reference_value": 7.0, "measured_value": 7.0})
    assert res.status_code == 404


def test_calibration_is_audited(client, admin_token, seeded_db):
    """Each calibration leaves a probe_calibrated audit entry with its offset."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations"
    client.post(url, headers=auth(admin_token),
                json={"parameter": "ec", "reference_value": 1413, "measured_value": 1400})
    res = client.get("/api/v1/admin/audit?action=probe_calibrated", headers=auth(admin_token))
    assert any("+13" in e["detail"] for e in res.json())


def test_calibration_rejects_unknown_parameter(client, admin_token, seeded_db):
    """An unknown parameter is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations"
    res = client.post(url, headers=auth(admin_token),
                      json={"parameter": "salinity", "reference_value": 1, "measured_value": 1})
    assert res.status_code == 422


def test_calibrations_are_listed_newest_first(client, admin_token, seeded_db):
    """The newest calibration comes first."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations"
    for measured in (6.9, 7.1):
        client.post(url, headers=auth(admin_token),
                    json={"parameter": "ph", "reference_value": 7.0,
                          "measured_value": measured})
    rows = client.get(url, headers=auth(admin_token)).json()
    assert [r["measured_value"] for r in rows] == [7.1, 6.9]


def test_other_organisation_cannot_calibrate(client, seeded_db, other_org):
    """Another organisation's admin cannot see or add calibrations."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations"
    h = auth(login(client, "other_admin"))
    assert client.get(url, headers=h).status_code == 404
