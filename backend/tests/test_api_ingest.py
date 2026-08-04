"""Black-box tests for the device ingestion API."""

import pytest

from app.models import Alert, AlertState, Reading
from tests.conftest import auth, get_site


@pytest.fixture()
def device(client, admin_token, seeded_db):
    """(site, headers) for the GSS Maroua primary node with a fresh key."""
    site = get_site(seeded_db, "GSS Maroua")
    key = client.post(f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/key",
                      headers=auth(admin_token)).json()["device_key"]
    return site, {"X-Device-Key": key}


def post(client, headers, *readings):
    return client.post("/api/v1/ingest", headers=headers, json={"readings": list(readings)})


def test_node_posts_a_batch(client, device, seeded_db):
    site, h = device
    res = post(client, h, {"parameter": "ph", "value": 6.1},
               {"parameter": "ec", "value": 950})
    assert res.status_code == 200 and res.json() == {"accepted": 2, "rejected": []}
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 2


def test_ingested_readings_drive_alerts(client, device, seeded_db):
    site, h = device
    post(client, h, {"parameter": "ph", "value": 4.8})
    post(client, h, {"parameter": "ph", "value": 4.7})
    alert = seeded_db.query(Alert).filter_by(site_id=site.id).one()
    assert alert.state is AlertState.notification_sent


def test_ingest_marks_the_node_seen(client, device, admin_token):
    site, h = device
    post(client, h, {"parameter": "ph", "value": 6.0})
    card = client.get(f"/api/v1/sites/{site.id}", headers=auth(admin_token)).json()
    assert card["node_online"] is True


def test_ingest_requires_a_valid_key(client, device):
    body = {"readings": [{"parameter": "ph", "value": 6.0}]}
    assert client.post("/api/v1/ingest", json=body).status_code == 401
    assert client.post("/api/v1/ingest", headers={"X-Device-Key": "vbk_wrong"},
                       json=body).status_code == 401


def test_ingest_rejects_nan_and_empty_batches(client, device):
    _, h = device
    assert client.post("/api/v1/ingest", headers=h, json={"readings": []}).status_code == 422
    res = client.post("/api/v1/ingest", headers={**h, "Content-Type": "application/json"},
                      content='{"readings": [{"parameter": "ph", "value": NaN}]}')
    assert res.status_code == 422
    assert res.json()["detail"][0]["loc"][-1] == "value"


def test_deactivated_site_cannot_ingest(client, device, admin_token):
    site, h = device
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=auth(admin_token))
    assert post(client, h, {"parameter": "ph", "value": 6.0}).status_code == 403


def test_implausible_values_are_rejected_individually(client, device, seeded_db):
    site, h = device
    res = post(client, h, {"parameter": "ph", "value": 6.0},
               {"parameter": "ph", "value": 15.2},
               {"parameter": "water_temp", "value": 85},
               {"parameter": "humidity", "value": 55})
    body = res.json()
    assert body["accepted"] == 2
    assert [r["index"] for r in body["rejected"]] == [1, 2]
    assert "error code" in body["rejected"][1]["reason"]
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 2
    # A broken probe must not open an alert.
    assert seeded_db.query(Alert).filter_by(site_id=site.id).count() == 0
