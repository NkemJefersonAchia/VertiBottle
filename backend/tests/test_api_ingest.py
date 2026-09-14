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
    """Send readings to the ingest endpoint."""
    return client.post("/api/v1/ingest", headers=headers, json={"readings": list(readings)})


def test_node_posts_a_batch(client, device, seeded_db):
    """A node with a key posts a batch and every reading is accepted."""
    site, h = device
    res = post(client, h, {"parameter": "ph", "value": 6.1},
               {"parameter": "ec", "value": 950})
    assert res.status_code == 200 and res.json() == {"accepted": 2, "rejected": []}
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 2


def test_ingested_readings_drive_alerts(client, device, seeded_db):
    """Two bad readings from a real node raise an alert, as simulated ones do."""
    site, h = device
    post(client, h, {"parameter": "ph", "value": 4.8})
    post(client, h, {"parameter": "ph", "value": 4.7})
    alert = seeded_db.query(Alert).filter_by(site_id=site.id).one()
    assert alert.state is AlertState.notification_sent


def test_ingest_marks_the_node_seen(client, device, admin_token):
    """Posting readings marks the node online."""
    site, h = device
    post(client, h, {"parameter": "ph", "value": 6.0})
    card = client.get(f"/api/v1/sites/{site.id}", headers=auth(admin_token)).json()
    assert card["node_online"] is True


def test_ingest_requires_a_valid_key(client, device):
    """Ingest needs a valid device key."""
    body = {"readings": [{"parameter": "ph", "value": 6.0}]}
    assert client.post("/api/v1/ingest", json=body).status_code == 401
    assert client.post("/api/v1/ingest", headers={"X-Device-Key": "vbk_wrong"},
                       json=body).status_code == 401


def test_ingest_rejects_nan_and_empty_batches(client, device):
    """Empty batches and NaN values are refused."""
    _, h = device
    assert client.post("/api/v1/ingest", headers=h, json={"readings": []}).status_code == 422
    res = client.post("/api/v1/ingest", headers={**h, "Content-Type": "application/json"},
                      content='{"readings": [{"parameter": "ph", "value": NaN}]}')
    assert res.status_code == 422
    assert res.json()["detail"][0]["loc"][-1] == "value"


def test_deactivated_site_cannot_ingest(client, device, admin_token):
    """A deactivated site's node gets 403."""
    site, h = device
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=auth(admin_token))
    assert post(client, h, {"parameter": "ph", "value": 6.0}).status_code == 403


def test_implausible_values_are_rejected_individually(client, device, seeded_db):
    """Impossible values are rejected one by one while the good readings in the batch are kept."""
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


def _iso(delta_seconds=0):
    """An ISO timestamp this many seconds from now."""
    from datetime import timedelta

    from app.models import utcnow
    return (utcnow() + timedelta(seconds=delta_seconds)).isoformat()


def test_future_and_stale_timestamps_are_rejected(client, device):
    """Readings from the future or older than retention are rejected with a reason."""
    _, h = device
    body = post(client, h, {"parameter": "ph", "value": 6.0, "ts": _iso(3600)},
                {"parameter": "ph", "value": 6.0, "ts": _iso(-100 * 3600)},
                {"parameter": "ph", "value": 6.0, "ts": _iso(-60)}).json()
    assert body["accepted"] == 1
    reasons = {r["index"]: r["reason"] for r in body["rejected"]}
    assert "future" in reasons[0] and "retention" in reasons[1]


def test_duplicates_are_rejected(client, device):
    """A resent reading with the same time is rejected as a duplicate."""
    _, h = device
    ts = _iso(-30)
    assert post(client, h, {"parameter": "ph", "value": 6.0, "ts": ts}).json()["accepted"] == 1
    again = post(client, h, {"parameter": "ph", "value": 6.0, "ts": ts}).json()
    assert again["accepted"] == 0 and again["rejected"][0]["reason"] == "duplicate reading"


def test_backlog_is_replayed_in_time_order(client, device, seeded_db):
    """A backlog sent out of order is evaluated oldest first."""
    site, h = device
    # Sent newest-first, as a naive buffer flush might: two out-of-band
    # readings that only escalate if evaluated oldest -> newest.
    post(client, h, {"parameter": "ph", "value": 4.7, "ts": _iso(-60)},
         {"parameter": "ph", "value": 4.8, "ts": _iso(-120)})
    alert = seeded_db.query(Alert).filter_by(site_id=site.id).one()
    assert alert.state is AlertState.notification_sent
    assert alert.trigger_value == 4.7


def test_late_reading_is_stored_but_does_not_move_alert_state(client, device, seeded_db):
    """A reading older than the latest one is stored but does not move alerts."""
    site, h = device
    post(client, h, {"parameter": "ph", "value": 6.0, "ts": _iso(-10)})
    # An out-of-band value from before the newest reading arrives late.
    post(client, h, {"parameter": "ph", "value": 4.0, "ts": _iso(-600)})
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 2
    assert seeded_db.query(Alert).filter_by(site_id=site.id).count() == 0


def test_heartbeat_reports_telemetry_and_keeps_node_online(client, device, admin_token):
    """A heartbeat records battery, signal and firmware and keeps the node online."""
    site, h = device
    res = client.post("/api/v1/ingest/heartbeat", headers=h,
                      json={"battery_pct": 41.5, "rssi_dbm": -97, "firmware": "1.4.2"})
    assert res.status_code == 200 and res.json() == {"commands": []}
    node = next(n for n in client.get("/api/v1/admin/health", headers=auth(admin_token)).json()
                if n["site_id"] == site.id)
    assert node["online"] is True
    assert (node["battery_pct"], node["rssi_dbm"], node["firmware"]) == (41.5, -97, "1.4.2")


def test_heartbeat_validates_telemetry(client, device):
    """Out-of-range battery or signal values are a 422."""
    _, h = device
    assert client.post("/api/v1/ingest/heartbeat", headers=h,
                       json={"battery_pct": 140}).status_code == 422
    assert client.post("/api/v1/ingest/heartbeat", headers=h,
                       json={"rssi_dbm": 20}).status_code == 422
    assert client.post("/api/v1/ingest/heartbeat", json={}).status_code == 401


def test_calibration_offset_is_applied(client, device, admin_token, seeded_db):
    """Readings are corrected by the node's latest calibration offset."""
    site, h = device
    client.post(f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/calibrations",
                headers=auth(admin_token),
                json={"parameter": "ph", "reference_value": 7.0, "measured_value": 6.8})
    post(client, h, {"parameter": "ph", "value": 6.0})
    assert seeded_db.query(Reading).filter_by(site_id=site.id).one().value == 6.2


def test_commands_flow_through_heartbeat(client, device, admin_token):
    """A switch command reaches the node in its heartbeat and is cleared when acknowledged."""
    site, h = device
    act = client.post(f"/api/v1/sites/{site.id}/actuators", headers=auth(admin_token),
                      json={"node_id": site.sensor_node.id, "kind": "pump",
                            "label": "Main pump", "channel": 2}).json()
    client.post(f"/api/v1/sites/{site.id}/actuators/{act['id']}/switch",
                headers=auth(admin_token), json={"on": True})
    cmds = client.post("/api/v1/ingest/heartbeat", headers=h, json={}).json()["commands"]
    (cmd,) = [c for c in cmds if c["channel"] == 2]
    assert cmd["on"] is True
    assert client.post(f"/api/v1/ingest/commands/{cmd['id']}/ack", headers=h).status_code == 204
    a = next(x for x in client.get(f"/api/v1/sites/{site.id}/actuators",
                                   headers=auth(admin_token)).json() if x["id"] == act["id"])
    assert a["state"] is True and a["pending"] is False
    again = client.post("/api/v1/ingest/heartbeat", headers=h, json={}).json()["commands"]
    assert cmd["id"] not in [c["id"] for c in again]


def test_rejected_readings_are_audited(client, device, seeded_db):
    """A batch with rejected readings leaves one readings_rejected audit entry."""
    from app.models import AuditLog
    _, h = device
    post(client, h, {"parameter": "ph", "value": 99}, {"parameter": "ph", "value": 6.0})
    entry = seeded_db.query(AuditLog).filter_by(action="readings_rejected").one()
    assert "1 reading(s) rejected" in entry.detail


def test_all_rejected_batch_still_counts_as_contact(client, device, seeded_db):
    """Even when every reading is refused, the node is marked as seen."""
    from app.models import SensorNode
    site, h = device
    res = post(client, h, {"parameter": "ph", "value": 99})
    assert res.json()["accepted"] == 0
    seeded_db.expire_all()
    assert seeded_db.get(SensorNode, site.sensor_node.id).last_seen is not None


def test_rejections_point_at_the_original_positions(client, device):
    """Each rejection names the reading's position in the batch as sent."""
    _, h = device
    res = post(client, h, {"parameter": "ph", "value": 6.0}, {"parameter": "ph", "value": -3},
               {"parameter": "ec", "value": 900}, {"parameter": "humidity", "value": 150})
    assert [r["index"] for r in res.json()["rejected"]] == [1, 3]


def test_batches_are_limited_to_200_readings(client, device):
    """A batch of more than 200 readings is a 422."""
    _, h = device
    readings = [{"parameter": "ph", "value": 6.0}] * 201
    assert client.post("/api/v1/ingest", headers=h,
                       json={"readings": readings}).status_code == 422


def test_unknown_parameter_is_a_422(client, device):
    """A reading for a parameter the system does not know is a 422."""
    _, h = device
    assert post(client, h, {"parameter": "co2", "value": 400}).status_code == 422


def test_heartbeat_requires_a_valid_key(client, device):
    """A heartbeat without a valid key is a 401."""
    assert client.post("/api/v1/ingest/heartbeat", json={}).status_code == 401
    assert client.post("/api/v1/ingest/heartbeat", headers={"X-Device-Key": "vbk_nope"},
                       json={}).status_code == 401


def test_ack_unknown_command_is_404(client, device):
    """Acknowledging a command that does not exist is a 404."""
    _, h = device
    assert client.post("/api/v1/ingest/commands/nope/ack", headers=h).status_code == 404


def test_node_cannot_ack_another_nodes_command(client, device, admin_token, seeded_db):
    """A command can only be acknowledged by the node it was sent to."""
    from app.models import Actuator, Command, SensorNode
    site, h = device
    other = SensorNode(site=site, label="Second node")
    seeded_db.add(other)
    seeded_db.flush()
    act = Actuator(node_id=other.id, kind="fan", label="Fan")
    seeded_db.add(act)
    seeded_db.flush()
    cmd = Command(node_id=other.id, actuator_id=act.id, turn_on=True, source="manual")
    seeded_db.add(cmd)
    seeded_db.commit()
    assert client.post(f"/api/v1/ingest/commands/{cmd.id}/ack",
                       headers=h).status_code == 404


def test_acknowledging_twice_is_harmless(client, device, admin_token):
    """A repeated acknowledgement is accepted and changes nothing."""
    site, h = device
    act = client.post(f"/api/v1/sites/{site.id}/actuators", headers=auth(admin_token),
                      json={"node_id": site.sensor_node.id, "kind": "light",
                            "label": "Lamp", "channel": 4}).json()
    client.post(f"/api/v1/sites/{site.id}/actuators/{act['id']}/switch",
                headers=auth(admin_token), json={"on": True})
    cmds = client.post("/api/v1/ingest/heartbeat", headers=h, json={}).json()["commands"]
    (cmd,) = [c for c in cmds if c["channel"] == 4]
    for _ in range(2):
        assert client.post(f"/api/v1/ingest/commands/{cmd['id']}/ack",
                           headers=h).status_code == 204


def test_revoked_key_is_refused(client, device, admin_token):
    """After the key is revoked the node can no longer post."""
    site, h = device
    client.delete(f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/key",
                  headers=auth(admin_token))
    assert post(client, h, {"parameter": "ph", "value": 6.0}).status_code == 401


def test_rotated_key_replaces_the_old_one(client, device, admin_token):
    """Issuing a new key stops the old one working."""
    site, h = device
    new = client.post(f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/key",
                      headers=auth(admin_token)).json()["device_key"]
    assert post(client, h, {"parameter": "ph", "value": 6.0}).status_code == 401
    assert post(client, {"X-Device-Key": new},
                {"parameter": "ph", "value": 6.0}).status_code == 200
