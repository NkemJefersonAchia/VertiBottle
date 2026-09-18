"""Black-box tests for sites, crops, traffic-light status, registration and
threshold management, including the RBAC business rules."""

from app.models import AlertState, SensorNode
from app.simulator import Simulator
from tests.conftest import auth, get_site, login, make_alert


def test_overview_lists_five_seeded_sites(client, coordinator_token):
    """The overview lists the five pilot sites: three schools and two community farms."""
    res = client.get("/api/v1/sites", headers=auth(coordinator_token))
    assert res.status_code == 200
    sites = res.json()
    assert len(sites) == 5
    assert {s["site_type"] for s in sites} == {"school", "community"}
    assert sum(s["site_type"] == "school" for s in sites) == 3


def test_site_without_readings_shows_offline(client, coordinator_token):
    """Fresh DB, simulator never ran: nodes have no heartbeat, so cards must
    show offline rather than a misleading green (SRS 5.3: operators should
    never be misled by out-of-date data)."""
    res = client.get("/api/v1/sites", headers=auth(coordinator_token))
    assert all(s["status"] == "offline" and not s["node_online"] for s in res.json())


def test_site_goes_green_after_readings(client, coordinator_token, seeded_db):
    """After one tick sites are green or at worst amber, never red."""
    Simulator().step(seeded_db)
    seeded_db.commit()
    res = client.get("/api/v1/sites", headers=auth(coordinator_token))
    statuses = {s["name"]: s["status"] for s in res.json()}
    # Drift is random but a single tick can at most create Watches (amber).
    assert all(st in ("green", "amber") for st in statuses.values())


def test_open_watch_shows_amber(client, coordinator_token, seeded_db):
    """A site with an open watch is amber."""
    Simulator().step(seeded_db)
    site = get_site(seeded_db, "Salak")
    make_alert(seeded_db, site, state=AlertState.watch)
    res = client.get(f"/api/v1/sites/{site.id}", headers=auth(coordinator_token))
    assert res.json()["status"] == "amber"


def test_sent_alert_shows_red_and_counts(client, coordinator_token, seeded_db):
    """A site with a sent alert is red and counts it as active."""
    Simulator().step(seeded_db)
    site = get_site(seeded_db, "Salak")
    make_alert(seeded_db, site, state=AlertState.notification_sent)
    res = client.get(f"/api/v1/sites/{site.id}", headers=auth(coordinator_token))
    body = res.json()
    assert body["status"] == "red"
    assert body["active_alerts"] == 1


def test_closed_alerts_do_not_affect_status(client, coordinator_token, seeded_db):
    """Closed alerts neither colour the site nor count as active."""
    Simulator().step(seeded_db)
    site = get_site(seeded_db, "Salak")
    make_alert(seeded_db, site, state=AlertState.closed)
    res = client.get(f"/api/v1/sites/{site.id}", headers=auth(coordinator_token))
    assert res.json()["status"] == "green"
    assert res.json()["active_alerts"] == 0


def test_site_detail_includes_profile_and_operators(client, school_op_token, seeded_db):
    """Site detail includes the crop profile and the site's operators."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.get(f"/api/v1/sites/{site.id}", headers=auth(school_op_token))
    body = res.json()
    assert body["crop_profile"]["ph_min"] == 5.5
    assert any(op["username"] == "school_op" for op in body["operators"])


def test_site_detail_unknown_id_is_404(client, admin_token):
    """An unknown site id is a 404."""
    assert client.get("/api/v1/sites/nope", headers=auth(admin_token)).status_code == 404


def test_crops_lists_all_four(client, agronomist_token):
    """The crop list has the four built-in crops."""
    res = client.get("/api/v1/crops", headers=auth(agronomist_token))
    assert {c["crop_name"] for c in res.json()} == {"lettuce", "spinach", "amaranth", "basil"}


# --- registration (FR 7.1, business rule: admin only) ---

def test_admin_can_register_site(client, admin_token, seeded_db):
    """An admin can register a site, and it comes with a sensor node."""
    res = client.post("/api/v1/sites", headers=auth(admin_token), json={
        "name": "CES Mora Farm", "site_type": "school",
        "location": "Mora", "crop_name": "basil", "connectivity": "gsm"})
    assert res.status_code == 201
    body = res.json()
    assert body["crop_name"] == "basil"
    # A sensor node is provisioned with the site.
    assert seeded_db.query(SensorNode).filter_by(site_id=body["id"]).count() == 1


def test_non_admin_cannot_register_site(client, coordinator_token, school_op_token):
    """Only admins can register sites."""
    for token in (coordinator_token, school_op_token):
        res = client.post("/api/v1/sites", headers=auth(token), json={
            "name": "X", "site_type": "school", "location": "Y", "crop_name": "basil"})
        assert res.status_code == 403


def test_register_with_unknown_crop_is_400(client, admin_token):
    """Registering with a crop that does not exist is a 400."""
    res = client.post("/api/v1/sites", headers=auth(admin_token), json={
        "name": "X", "site_type": "school", "location": "Y", "crop_name": "cassava"})
    assert res.status_code == 400


def test_register_site_rejects_blank_names_and_unknown_connectivity(client, admin_token):
    """Blank or overlong names, blank locations and unknown connectivity are each a 422."""
    base = {"name": "Valid Farm", "site_type": "school", "location": "Mora",
            "crop_name": "basil"}
    for override in ({"name": ""}, {"location": ""}, {"name": "x" * 129},
                     {"connectivity": "lora"}):
        res = client.post("/api/v1/sites", headers=auth(admin_token),
                          json={**base, **override})
        assert res.status_code == 422, override


def test_registration_is_audited(client, admin_token):
    """Registering a site leaves a site_registered audit entry."""
    client.post("/api/v1/sites", headers=auth(admin_token), json={
        "name": "Audit Farm", "site_type": "community", "location": "Z", "crop_name": "lettuce"})
    res = client.get("/api/v1/admin/audit?action=site_registered", headers=auth(admin_token))
    assert any("Audit Farm" in e["detail"] for e in res.json())


# --- thresholds (business rule: admin or coordinator; tamper-logged) ---

def test_coordinator_can_update_thresholds(client, coordinator_token, seeded_db):
    """Coordinators can change a site's band."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds",
                       headers=auth(coordinator_token), json={"ph_max": 6.8})
    assert res.status_code == 200
    assert res.json()["ph_max"] == 6.8


def test_operator_cannot_update_thresholds(client, school_op_token, seeded_db):
    """Operators cannot change bands."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds",
                       headers=auth(school_op_token), json={"ph_max": 9.9})
    assert res.status_code == 403


def test_threshold_update_cannot_invert_a_band(client, admin_token, seeded_db):
    """A band cannot be inverted, whether both ends change at once or one end crosses the other."""
    site = get_site(seeded_db, "GSS Maroua")  # lettuce pH 5.5-6.5
    url, h = f"/api/v1/sites/{site.id}/thresholds", auth(admin_token)
    # Both ends in one request...
    res = client.patch(url, headers=h, json={"ph_min": 7.0, "ph_max": 6.0})
    assert res.status_code == 422
    # ...or one end crossing the stored other end.
    res = client.patch(url, headers=h, json={"ph_min": 6.9})
    assert res.status_code == 422
    assert "ph_min" in res.json()["detail"]
    # Nothing was changed by the rejected requests.
    crop = client.get(f"/api/v1/sites/{site.id}", headers=h).json()["crop_profile"]
    assert (crop["ph_min"], crop["ph_max"]) == (5.5, 6.5)


def test_threshold_values_must_be_physically_possible(client, admin_token, seeded_db):
    """Impossible values such as pH 65 or 120% humidity are a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/thresholds", auth(admin_token)
    for bad in ({"ph_max": 65}, {"humidity_max": 120}, {"ec_min": -1},
                {"air_temp_max": 400}):
        assert client.patch(url, headers=h, json=bad).status_code == 422, bad


def test_threshold_change_tamper_logged_with_old_and_new(client, admin_token, seeded_db):
    """SRS 5.4: threshold changes log operator id, old value, new value."""
    site = get_site(seeded_db, "GSS Maroua")
    client.patch(f"/api/v1/sites/{site.id}/thresholds",
                 headers=auth(admin_token), json={"ph_min": 5.2})
    res = client.get("/api/v1/admin/audit?action=threshold_changed", headers=auth(admin_token))
    entry = res.json()[0]
    assert entry["actor"] == "admin"
    assert "5.5 -> 5.2" in entry["detail"]


def test_threshold_crop_switch(client, admin_token, seeded_db):
    """A site can switch to another crop."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds",
                       headers=auth(admin_token), json={"crop_name": "basil"})
    assert res.status_code == 200
    assert res.json()["crop_name"] == "basil"


def test_threshold_unknown_crop_is_400(client, admin_token, seeded_db):
    """Switching to a crop that does not exist is a 400."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds",
                       headers=auth(admin_token), json={"crop_name": "cassava"})
    assert res.status_code == 400


# --- organisation isolation ---

def test_overview_only_lists_own_organisation(client, other_org):
    """Each organisation's overview lists only its own sites."""
    pilot = client.get("/api/v1/sites", headers=auth(login(client, "coordinator"))).json()
    other = client.get("/api/v1/sites", headers=auth(login(client, "other_coord"))).json()
    assert len(pilot) == 5 and "Other Co Greenhouse" not in {s["name"] for s in pilot}
    assert [s["name"] for s in other] == ["Other Co Greenhouse"]


def test_other_organisations_sites_are_404(client, other_org, seeded_db):
    """Another organisation's site looks missing for reading and editing."""
    pilot_site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{pilot_site.id}", headers=h).status_code == 404
    res = client.patch(f"/api/v1/sites/{pilot_site.id}/thresholds", headers=h,
                       json={"ph_max": 6.4})
    assert res.status_code == 404


def test_registered_site_joins_the_admins_organisation(client, other_org):
    """A new site belongs to the organisation of the admin who registered it."""
    h = auth(login(client, "other_admin"))
    client.post("/api/v1/sites", headers=h, json={
        "name": "Other Co Field 2", "site_type": "school", "location": "Garoua",
        "crop_name": "basil"})
    names = {s["name"] for s in client.get("/api/v1/sites", headers=h).json()}
    assert names == {"Other Co Greenhouse", "Other Co Field 2"}
    pilot = client.get("/api/v1/sites", headers=auth(login(client, "admin"))).json()
    assert "Other Co Field 2" not in {s["name"] for s in pilot}


# --- per-site overrides ---

def test_threshold_edit_only_affects_that_site(client, admin_token, seeded_db):
    """Changing one site's band leaves other sites with the same crop alone."""
    maroua = get_site(seeded_db, "GSS Maroua")      # lettuce
    jeunesse = get_site(seeded_db, "Jeunesse")      # also lettuce
    h = auth(admin_token)
    res = client.patch(f"/api/v1/sites/{maroua.id}/thresholds", headers=h,
                       json={"ph_max": 6.8})
    assert res.json()["ph_max"] == 6.8 and res.json()["overridden"] == ["ph"]
    other = client.get(f"/api/v1/sites/{jeunesse.id}", headers=h).json()
    assert other["thresholds"]["ph_max"] == 6.5
    assert other["crop_profile"]["ph_max"] == 6.5   # shared crop untouched


def test_override_drives_the_rule_engine(seeded_db):
    """The rule engine uses a site's override, not the crop default."""
    from app import rule_engine
    from app.models import Parameter, Reading, SiteThreshold

    site = get_site(seeded_db, "GSS Maroua")
    site.threshold_overrides.append(
        SiteThreshold(parameter=Parameter.ph, band_min=4.0, band_max=7.0))
    seeded_db.commit()
    reading = Reading(site_id=site.id, node_id=site.sensor_node.id,
                      parameter=Parameter.ph, value=4.8)  # outside 5.5-6.5, inside 4-7
    seeded_db.add(reading)
    assert rule_engine.evaluate(seeded_db, reading, site) is None


def test_crop_switch_clears_overrides(client, admin_token, seeded_db):
    """Switching crop drops the old site overrides."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/thresholds", auth(admin_token)
    client.patch(url, headers=h, json={"humidity_max": 85})
    res = client.patch(url, headers=h, json={"crop_name": "basil"})
    assert res.json()["overridden"] == []
    assert res.json()["humidity_max"] == 75   # basil's default


def test_reset_threshold_returns_to_crop_default(client, admin_token, coordinator_token,
                                                 school_op_token, seeded_db):
    """Resetting a parameter returns it to the crop default; operators cannot."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    client.patch(f"/api/v1/sites/{site.id}/thresholds", headers=h, json={"ph_max": 6.9})
    url = f"/api/v1/sites/{site.id}/thresholds/ph"
    assert client.delete(url, headers=auth(school_op_token)).status_code == 403
    res = client.delete(url, headers=auth(coordinator_token))
    assert res.status_code == 200
    assert res.json()["ph_max"] == 6.5 and res.json()["overridden"] == []
    assert client.delete(url, headers=h).status_code == 200   # idempotent
    assert client.delete(f"/api/v1/sites/{site.id}/thresholds/nonsense",
                         headers=h).status_code == 422


# --- deactivation (soft delete) ---

def test_deactivated_site_leaves_the_overview_but_keeps_its_detail(client, admin_token,
                                                                   seeded_db):
    """A deactivated site drops out of the overview but its detail stays readable."""
    site = get_site(seeded_db, "Salak")
    h = auth(admin_token)
    res = client.post(f"/api/v1/sites/{site.id}/deactivate", headers=h)
    assert res.status_code == 200 and res.json()["status"] == "inactive"
    names = {s["name"] for s in client.get("/api/v1/sites", headers=h).json()}
    assert "EP Salak School Garden" not in names
    every = client.get("/api/v1/sites?include_inactive=true", headers=h).json()
    assert len(every) == 5
    assert client.get(f"/api/v1/sites/{site.id}", headers=h).status_code == 200

    client.post(f"/api/v1/sites/{site.id}/reactivate", headers=h)
    assert len(client.get("/api/v1/sites", headers=h).json()) == 5


def test_only_admins_deactivate(client, coordinator_token, seeded_db):
    """Only admins can deactivate sites."""
    site = get_site(seeded_db, "Salak")
    res = client.post(f"/api/v1/sites/{site.id}/deactivate", headers=auth(coordinator_token))
    assert res.status_code == 403


def test_deactivation_closes_the_sites_open_alerts(client, admin_token, seeded_db):
    """Deactivating a site closes its open alerts."""
    from app.models import Alert

    site = get_site(seeded_db, "Salak")
    sent = make_alert(seeded_db, site)
    acked = make_alert(seeded_db, site, state=AlertState.acknowledged)
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=auth(admin_token))
    seeded_db.expire_all()
    for alert_id in (sent.id, acked.id):
        alert = seeded_db.get(Alert, alert_id)
        assert alert.state is AlertState.closed
        assert alert.close_reason == "site_deactivated"


# --- sensor nodes ---

def test_admin_adds_a_second_node(client, admin_token, seeded_db):
    """An admin can add a second node to a site."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    res = client.post(f"/api/v1/sites/{site.id}/nodes", headers=h,
                      json={"label": "Air box", "connectivity": "gsm"})
    assert res.status_code == 201
    detail = client.get(f"/api/v1/sites/{site.id}", headers=h).json()
    assert [n["label"] for n in detail["nodes"]] == ["Main node", "Air box"]
    health = client.get("/api/v1/admin/health", headers=h).json()
    assert sum(1 for n in health if n["site_name"] == "GSS Maroua Bottle Farm") == 2


def test_node_labels_are_unique_per_site(client, admin_token, coordinator_token, seeded_db):
    """Node labels are unique within a site, and only admins add nodes."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes"
    assert client.post(url, headers=auth(admin_token),
                       json={"label": "Main node"}).status_code == 409
    assert client.post(url, headers=auth(coordinator_token),
                       json={"label": "X"}).status_code == 403


def test_site_is_online_if_any_node_reports(client, admin_token, seeded_db):
    """A site is online when any of its nodes reports."""
    from app.models import utcnow

    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(SensorNode(site=site, label="Air box", last_seen=utcnow()))
    seeded_db.commit()
    card = client.get(f"/api/v1/sites/{site.id}", headers=auth(admin_token)).json()
    assert card["node_online"] is True and card["status"] == "green"


def test_issue_rotate_and_revoke_a_node_key(client, admin_token, seeded_db):
    """A node key can be issued, rotated and revoked, and only its prefix is shown afterwards."""
    site = get_site(seeded_db, "GSS Maroua")
    node = site.sensor_node
    url, h = f"/api/v1/sites/{site.id}/nodes/{node.id}/key", auth(admin_token)

    first = client.post(url, headers=h).json()["device_key"]
    detail = client.get(f"/api/v1/sites/{site.id}", headers=h).json()
    shown = detail["nodes"][0]
    assert first.startswith(shown["key_prefix"]) and "device_key" not in shown

    second = client.post(url, headers=h).json()["device_key"]
    assert second != first
    assert client.delete(url, headers=h).status_code == 204
    assert client.get(f"/api/v1/sites/{site.id}",
                      headers=h).json()["nodes"][0]["key_prefix"] is None

    actions = [e["action"] for e in client.get(
        "/api/v1/admin/audit", headers=h).json() if e["action"].startswith("node_key")]
    assert actions == ["node_key_revoked", "node_key_rotated", "node_key_issued"]


def test_node_keys_are_admin_only_and_scoped(client, coordinator_token, other_org, seeded_db):
    """Only admins of the site's organisation can issue node keys."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/nodes/{site.sensor_node.id}/key"
    assert client.post(url, headers=auth(coordinator_token)).status_code == 403
    assert client.post(url, headers=auth(login(client, "other_admin"))).status_code == 404
    assert client.post(f"/api/v1/sites/{site.id}/nodes/nope/key",
                       headers=auth(login(client, "admin"))).status_code == 404


def test_admin_can_rename_a_site(client, admin_token, seeded_db):
    """An admin can rename a site."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}", headers=auth(admin_token),
                       json={"name": "GSS Maroua North"})
    assert res.status_code == 200 and res.json()["name"] == "GSS Maroua North"


def test_overview_cache_serves_repeat_requests(client, admin_token, monkeypatch):
    """With the cache on, a repeat overview request does not query alerts again."""
    from app.config import settings
    from app.routers import sites
    from tests.conftest import auth

    monkeypatch.setattr(settings, "OVERVIEW_CACHE_SECONDS", 60)
    sites.clear_overview_cache()
    first = client.get("/api/v1/sites", headers=auth(admin_token)).json()
    calls = []
    monkeypatch.setattr(sites, "_open_alerts_by_site", lambda *a: calls.append(1) or {})
    assert client.get("/api/v1/sites", headers=auth(admin_token)).json() == first
    assert calls == []
    sites.clear_overview_cache()


def test_renaming_a_site_is_admin_only(client, coordinator_token, seeded_db):
    """Coordinators cannot edit a site's details."""
    site = get_site(seeded_db, "GSS Maroua")
    assert client.patch(f"/api/v1/sites/{site.id}", json={"name": "New"},
                        headers=auth(coordinator_token)).status_code == 403


def test_site_coordinates_must_be_on_the_globe(client, admin_token, seeded_db):
    """Latitude is -90 to 90 and longitude -180 to 180."""
    site = get_site(seeded_db, "GSS Maroua")
    for bad in ({"latitude": 91}, {"longitude": -181}):
        assert client.patch(f"/api/v1/sites/{site.id}", json=bad,
                            headers=auth(admin_token)).status_code == 422


def test_empty_site_update_is_not_audited(client, admin_token, seeded_db):
    """An edit with no fields is accepted and leaves no audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    assert client.patch(f"/api/v1/sites/{site.id}", json={}, headers=h).status_code == 200
    assert client.get("/api/v1/admin/audit?action=site_updated", headers=h).json() == []


def test_inactive_sites_can_be_listed(client, admin_token, seeded_db):
    """include_inactive brings a deactivated site back into the list, marked inactive."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=h)
    cards = client.get("/api/v1/sites?include_inactive=true", headers=h).json()
    assert len(cards) == 5
    assert next(c for c in cards if c["id"] == site.id)["status"] == "inactive"


def test_reactivated_site_returns_to_the_overview(client, admin_token, seeded_db):
    """Reactivating puts a site back in the default overview."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    client.post(f"/api/v1/sites/{site.id}/deactivate", headers=h)
    assert len(client.get("/api/v1/sites", headers=h).json()) == 4
    client.post(f"/api/v1/sites/{site.id}/reactivate", headers=h)
    assert len(client.get("/api/v1/sites", headers=h).json()) == 5


def test_deactivating_twice_is_audited_once(client, admin_token, seeded_db):
    """Deactivating an inactive site changes nothing and adds no second entry."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    for _ in range(2):
        assert client.post(f"/api/v1/sites/{site.id}/deactivate", headers=h).status_code == 200
    entries = client.get("/api/v1/admin/audit?action=site_deactivated", headers=h).json()
    assert len(entries) == 1


def test_resetting_without_an_override_is_a_no_op(client, admin_token, seeded_db):
    """Resetting a parameter that follows the crop default succeeds and is not audited."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(admin_token)
    res = client.delete(f"/api/v1/sites/{site.id}/thresholds/ph", headers=h)
    assert res.status_code == 200 and res.json()["overridden"] == []
    assert client.get("/api/v1/admin/audit?action=threshold_changed", headers=h).json() == []


def test_key_for_an_unknown_node_is_404(client, admin_token, seeded_db):
    """Issuing a key for a node the site does not have is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    assert client.post(f"/api/v1/sites/{site.id}/nodes/nope/key",
                       headers=auth(admin_token)).status_code == 404


def test_key_for_another_sites_node_is_404(client, admin_token, seeded_db):
    """A node can only be reached through its own site."""
    site, other = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Makabay")
    assert client.post(f"/api/v1/sites/{site.id}/nodes/{other.sensor_node.id}/key",
                       headers=auth(admin_token)).status_code == 404
