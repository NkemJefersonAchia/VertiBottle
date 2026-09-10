"""Tests for equipment rules and schedules."""

from app.models import Command, Parameter, Reading, utcnow
from app.rule_engine import evaluate
from tests.conftest import auth, get_site, login


def test_rule_switches_actuator_on_alert(client, admin_token, seeded_db):
    """A low-water rule queues a command to turn the refill pump on when the water-level alert is
    raised.
    """
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}/actuators"
    act = client.post(base, headers=h, json={"node_id": site.sensor_node.id, "kind": "pump",
                                             "label": "Refill pump"}).json()
    client.post(f"{base}/{act['id']}/rules", headers=h,
                json={"parameter": "water_level", "when": "low"})
    lo, _ = site.band(Parameter.water_level)
    for _ in range(2):
        r = Reading(site_id=site.id, node_id=site.sensor_node.id,
                    parameter=Parameter.water_level, value=lo - 5, ts=utcnow())
        seeded_db.add(r)
        evaluate(seeded_db, r, site)
    seeded_db.commit()
    cmd = seeded_db.query(Command).one()
    assert cmd.turn_on is True and cmd.source == "rule"


def test_schedule_needs_both_ends(client, admin_token, seeded_db):
    """A schedule with only an on time or only an off time is rejected."""
    site = get_site(seeded_db, "GSS Maroua")
    h, base = auth(admin_token), f"/api/v1/sites/{site.id}/actuators"
    act = client.post(base, headers=h, json={"node_id": site.sensor_node.id, "kind": "light",
                                             "label": "Light"}).json()
    assert client.put(f"{base}/{act['id']}/schedule", headers=h,
                      json={"schedule_on": 360}).status_code == 422


def _fan(client, token, site):
    """Add a fan to the site's main node and return it."""
    return client.post(f"/api/v1/sites/{site.id}/actuators", headers=auth(token),
                       json={"node_id": site.sensor_node.id, "kind": "fan",
                             "label": "Test fan", "channel": 3}).json()


def test_new_equipment_starts_off(client, admin_token, seeded_db):
    """New equipment starts switched off with no schedule and nothing pending."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    assert fan["state"] is False and fan["schedule_on"] is None and fan["pending"] is False


def test_equipment_on_unknown_node_is_400(client, admin_token, seeded_db):
    """Equipment must be on one of the site's nodes."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/actuators", headers=auth(admin_token),
                      json={"node_id": "nope", "kind": "pump", "label": "P"})
    assert res.status_code == 400


def test_equipment_kind_and_channel_are_checked(client, admin_token, seeded_db):
    """Unknown kinds and channels outside 0 to 15 are a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/actuators"
    for bad in ({"kind": "heater"}, {"kind": "fan", "channel": 16}):
        body = {"node_id": site.sensor_node.id, "label": "X", **bad}
        assert client.post(url, headers=auth(admin_token), json=body).status_code == 422


def test_operators_cannot_add_equipment(client, school_op_token, seeded_db):
    """Only admins and coordinators add equipment."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/actuators", headers=auth(school_op_token),
                      json={"node_id": site.sensor_node.id, "kind": "fan", "label": "X"})
    assert res.status_code == 403


def test_operator_can_switch_equipment(client, admin_token, school_op_token, seeded_db):
    """Any user of the site can switch equipment, which queues a command."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    res = client.post(f"/api/v1/sites/{site.id}/actuators/{fan['id']}/switch",
                      headers=auth(school_op_token), json={"on": True})
    assert res.status_code == 200 and res.json()["pending"] is True


def test_only_the_latest_command_is_kept(client, admin_token, seeded_db):
    """Switching twice before the node collects leaves one command, the latest."""
    from app.models import Command
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    url = f"/api/v1/sites/{site.id}/actuators/{fan['id']}/switch"
    client.post(url, headers=auth(admin_token), json={"on": True})
    client.post(url, headers=auth(admin_token), json={"on": False})
    cmds = seeded_db.query(Command).filter_by(actuator_id=fan["id"]).all()
    assert len(cmds) == 1 and cmds[0].turn_on is False


def test_manual_switch_sets_the_override_window(client, admin_token, seeded_db):
    """A manual switch holds off the schedule for the minutes given."""
    from datetime import timedelta

    from app.models import Actuator, ensure_utc, utcnow
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    client.post(f"/api/v1/sites/{site.id}/actuators/{fan['id']}/switch",
                headers=auth(admin_token), json={"on": True, "minutes": 30})
    seeded_db.expire_all()
    until = ensure_utc(seeded_db.get(Actuator, fan["id"]).override_until)
    assert timedelta(minutes=29) < until - utcnow() <= timedelta(minutes=30)


def test_switch_duration_is_bounded(client, admin_token, seeded_db):
    """A manual switch lasts 1 minute to 24 hours."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    url = f"/api/v1/sites/{site.id}/actuators/{fan['id']}/switch"
    for minutes in (0, 24 * 60 + 1):
        assert client.post(url, headers=auth(admin_token),
                           json={"on": True, "minutes": minutes}).status_code == 422


def test_schedule_can_be_set_and_cleared(client, admin_token, seeded_db):
    """A schedule can be set and then cleared by sending neither end."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    url = f"/api/v1/sites/{site.id}/actuators/{fan['id']}/schedule"
    res = client.put(url, headers=auth(admin_token),
                     json={"schedule_on": 360, "schedule_off": 1080})
    assert (res.json()["schedule_on"], res.json()["schedule_off"]) == (360, 1080)
    res = client.put(url, headers=auth(admin_token), json={})
    assert res.json()["schedule_on"] is None and res.json()["schedule_off"] is None


def test_schedule_minutes_must_be_within_a_day(client, admin_token, seeded_db):
    """Schedule times are minutes after midnight, 0 to 1439."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    url = f"/api/v1/sites/{site.id}/actuators/{fan['id']}/schedule"
    res = client.put(url, headers=auth(admin_token),
                     json={"schedule_on": 0, "schedule_off": 1440})
    assert res.status_code == 422


def test_add_list_and_delete_a_rule(client, admin_token, seeded_db):
    """A rule can be added, listed and deleted; deleting it again is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    url = f"/api/v1/sites/{site.id}/actuators/{fan['id']}/rules"
    rule = client.post(url, headers=auth(admin_token),
                       json={"parameter": "air_temp", "when": "high"}).json()
    assert rule["turn_on"] is True
    assert [r["id"] for r in client.get(url, headers=auth(admin_token)).json()] == [rule["id"]]
    assert client.delete(f"{url}/{rule['id']}", headers=auth(admin_token)).status_code == 204
    assert client.delete(f"{url}/{rule['id']}", headers=auth(admin_token)).status_code == 404


def test_rule_direction_must_be_low_or_high(client, admin_token, seeded_db):
    """A rule's direction is low or high."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    res = client.post(f"/api/v1/sites/{site.id}/actuators/{fan['id']}/rules",
                      headers=auth(admin_token), json={"parameter": "ph", "when": "odd"})
    assert res.status_code == 422


def test_switch_is_audited(client, admin_token, seeded_db):
    """A manual switch is audited with the direction and duration."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    client.post(f"/api/v1/sites/{site.id}/actuators/{fan['id']}/switch",
                headers=auth(admin_token), json={"on": True, "minutes": 15})
    res = client.get("/api/v1/admin/audit?action=actuator_switched", headers=auth(admin_token))
    assert any("Test fan on for 15 min" in e["detail"] for e in res.json())


def test_unknown_equipment_is_404(client, admin_token, seeded_db):
    """Switching equipment that does not exist is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/actuators/nope/switch",
                      headers=auth(admin_token), json={"on": True})
    assert res.status_code == 404


def test_equipment_of_another_site_is_404(client, admin_token, seeded_db):
    """Equipment cannot be switched through a different site's address."""
    maroua, salak = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Salak")
    fan = _fan(client, admin_token, maroua)
    res = client.post(f"/api/v1/sites/{salak.id}/actuators/{fan['id']}/switch",
                      headers=auth(admin_token), json={"on": True})
    assert res.status_code == 404


def test_other_organisation_cannot_see_equipment(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's equipment."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/actuators", headers=h).status_code == 404


def test_runtime_is_zero_for_equipment_never_run(client, admin_token, seeded_db):
    """Equipment that never ran shows 0 hours."""
    site = get_site(seeded_db, "GSS Maroua")
    fan = _fan(client, admin_token, site)
    rows = client.get(f"/api/v1/sites/{site.id}/actuators/runtime",
                      headers=auth(admin_token)).json()
    assert next(r for r in rows if r["id"] == fan["id"])["hours"] == 0


def test_equipment_is_listed_by_label(client, admin_token, seeded_db):
    """Equipment is listed alphabetically by label."""
    site = get_site(seeded_db, "GSS Maroua")
    labels = [a["label"] for a in client.get(f"/api/v1/sites/{site.id}/actuators",
                                             headers=auth(admin_token)).json()]
    assert labels == sorted(labels)
