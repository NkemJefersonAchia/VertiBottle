"""Black-box tests for the alert endpoints: listing, acknowledgement and
closure, with every RBAC and state-machine refusal the API promises."""

from app.models import AlertState
from tests.conftest import auth, get_site, login, make_alert


def test_list_alerts_includes_site_name_and_state(client, coordinator_token, seeded_db):
    """Listed alerts carry their site's name and current state."""
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site)
    res = client.get("/api/v1/alerts", headers=auth(coordinator_token))
    a = res.json()[0]
    assert a["site_name"] == "GSS Maroua Bottle Farm"
    assert a["state"] == "notification_sent"


def test_active_filter_excludes_closed(client, coordinator_token, seeded_db):
    """active=true leaves out closed alerts."""
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site, state=AlertState.closed)
    make_alert(seeded_db, site, state=AlertState.watch)
    res = client.get("/api/v1/alerts?active=true", headers=auth(coordinator_token))
    states = {a["state"] for a in res.json()}
    assert "closed" not in states and "watch" in states


def test_site_filter(client, coordinator_token, seeded_db):
    """Filtering by site returns only that site's alerts."""
    make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    make_alert(seeded_db, get_site(seeded_db, "Salak"))
    site = get_site(seeded_db, "Salak")
    res = client.get(f"/api/v1/alerts?site_id={site.id}", headers=auth(coordinator_token))
    assert all(a["site_id"] == site.id for a in res.json())
    assert len(res.json()) == 1


def test_list_alerts_pages_with_limit_and_offset(client, coordinator_token, seeded_db):
    """Alert pages follow limit and offset without overlap."""
    site = get_site(seeded_db, "GSS Maroua")
    for _ in range(3):
        make_alert(seeded_db, site)
    h = auth(coordinator_token)
    first = client.get("/api/v1/alerts?limit=2", headers=h).json()
    rest = client.get("/api/v1/alerts?limit=2&offset=2", headers=h).json()
    assert len(first) == 2 and len(rest) == 1
    assert {a["id"] for a in first}.isdisjoint({a["id"] for a in rest})


def test_list_alerts_rejects_out_of_range_limit(client, coordinator_token):
    """Zero, oversized limits and negative offsets are each a 422."""
    h = auth(coordinator_token)
    assert client.get("/api/v1/alerts?limit=0", headers=h).status_code == 422
    assert client.get("/api/v1/alerts?limit=5000", headers=h).status_code == 422
    assert client.get("/api/v1/alerts?offset=-1", headers=h).status_code == 422


# --- acknowledge ---

def test_operator_acks_own_site(client, school_op_token, seeded_db):
    """An operator can acknowledge an alert at their own site, and it records who did."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    res = client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(school_op_token))
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "acknowledged"
    assert body["acknowledged_at"] is not None
    assert body["acknowledged_by"] is not None


def test_operator_cannot_ack_other_site(client, school_op_token, seeded_db):
    """Business rule: operators only acknowledge on their assigned site."""
    alert = make_alert(seeded_db, get_site(seeded_db, "Makabay"))
    res = client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(school_op_token))
    assert res.status_code == 403


def test_coordinator_can_ack_any_site(client, coordinator_token, seeded_db):
    """Coordinators can acknowledge alerts at any site."""
    alert = make_alert(seeded_db, get_site(seeded_db, "Makabay"))
    res = client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(coordinator_token))
    assert res.status_code == 200


def test_double_ack_is_409(client, coordinator_token, seeded_db):
    """Acknowledging an already acknowledged alert is a 409."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(coordinator_token))
    res = client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(coordinator_token))
    assert res.status_code == 409


def test_ack_watch_state_is_409(client, coordinator_token, seeded_db):
    """The state machine has no Watch -> Acknowledged edge; the API must
    refuse rather than corrupt the lifecycle."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"), state=AlertState.watch)
    res = client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(coordinator_token))
    assert res.status_code == 409


def test_ack_unknown_alert_is_404(client, coordinator_token):
    """Acknowledging an alert that does not exist is a 404."""
    assert client.post("/api/v1/alerts/nope/ack",
                       headers=auth(coordinator_token)).status_code == 404


def test_ack_is_audited(client, school_op_token, admin_token, seeded_db):
    """Acknowledging leaves an alert_acknowledged audit entry naming the operator."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(school_op_token))
    res = client.get("/api/v1/admin/audit?action=alert_acknowledged", headers=auth(admin_token))
    assert any(e["actor"] == "school_op" for e in res.json())


# --- close ---

def test_coordinator_closes_resolved_alert(client, coordinator_token, seeded_db):
    """A coordinator can close a resolved alert."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                       state=AlertState.resolved)
    res = client.post(f"/api/v1/alerts/{alert.id}/close", headers=auth(coordinator_token))
    assert res.status_code == 200
    assert res.json()["state"] == "closed"
    assert res.json()["close_reason"] == "closed_by_staff"


def test_operator_cannot_close(client, school_op_token, seeded_db):
    """Operators cannot close alerts."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                       state=AlertState.resolved)
    res = client.post(f"/api/v1/alerts/{alert.id}/close", headers=auth(school_op_token))
    assert res.status_code == 403


def test_close_unresolved_alert_is_409(client, admin_token, seeded_db):
    """Only resolved alerts can be closed."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                       state=AlertState.acknowledged)
    res = client.post(f"/api/v1/alerts/{alert.id}/close", headers=auth(admin_token))
    assert res.status_code == 409


# --- organisation isolation ---

def test_alert_list_hides_other_organisations(client, other_org, seeded_db):
    """Each organisation sees only its own alerts."""
    make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    make_alert(seeded_db, get_site(seeded_db, "Other Co"))
    pilot = client.get("/api/v1/alerts", headers=auth(login(client, "coordinator"))).json()
    other = client.get("/api/v1/alerts", headers=auth(login(client, "other_coord"))).json()
    assert [a["site_name"] for a in pilot] == ["GSS Maroua Bottle Farm"]
    assert [a["site_name"] for a in other] == ["Other Co Greenhouse"]


def test_cannot_ack_or_close_another_organisations_alert(client, other_org, seeded_db):
    """Another organisation's alerts cannot be acknowledged or closed."""
    sent = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    resolved = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                          state=AlertState.resolved)
    h = auth(login(client, "other_admin"))
    assert client.post(f"/api/v1/alerts/{sent.id}/ack", headers=h).status_code == 404
    assert client.post(f"/api/v1/alerts/{resolved.id}/close", headers=h).status_code == 404


def test_ack_records_the_user(client, school_op_token, seeded_db):
    """The alert keeps the id of the user who acknowledged it."""
    from tests.conftest import get_user
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    client.post(f"/api/v1/alerts/{alert.id}/ack", headers=auth(school_op_token))
    seeded_db.refresh(alert)
    assert alert.acknowledged_by == get_user(seeded_db, "school_op").id
    assert alert.acknowledged_at is not None


def test_close_records_the_reason(client, coordinator_token, seeded_db):
    """An alert closed by staff is marked closed_by_staff."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"), state=AlertState.resolved)
    client.post(f"/api/v1/alerts/{alert.id}/close", headers=auth(coordinator_token))
    seeded_db.refresh(alert)
    assert alert.close_reason == "closed_by_staff"


def test_close_is_audited(client, coordinator_token, admin_token, seeded_db):
    """Closing an alert leaves an alert_closed entry naming the coordinator."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"), state=AlertState.resolved)
    client.post(f"/api/v1/alerts/{alert.id}/close", headers=auth(coordinator_token))
    entries = client.get("/api/v1/admin/audit?action=alert_closed",
                         headers=auth(admin_token)).json()
    assert len(entries) == 1 and "ph alert" in entries[0]["detail"]


def test_close_unknown_alert_is_404(client, coordinator_token):
    """Closing an alert that does not exist is a 404."""
    assert client.post("/api/v1/alerts/nope/close",
                       headers=auth(coordinator_token)).status_code == 404


def test_active_filter_excludes_resolved(client, coordinator_token, seeded_db):
    """Resolved alerts are no longer open, even before staff close them."""
    make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"), state=AlertState.resolved)
    h = auth(coordinator_token)
    assert client.get("/api/v1/alerts?active=true", headers=h).json() == []
    assert len(client.get("/api/v1/alerts", headers=h).json()) == 1


def test_agronomist_cannot_ack(client, agronomist_token, seeded_db):
    """Agronomists have no site of their own, so they cannot acknowledge alerts."""
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    assert client.post(f"/api/v1/alerts/{alert.id}/ack",
                       headers=auth(agronomist_token)).status_code == 403
