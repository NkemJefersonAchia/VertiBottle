"""Black-box tests for administration: audit log access and immutability,
node health, and operator management (FR 7.2, FR 8)."""

from datetime import timedelta

from app.models import SensorNode, utcnow
from app.simulator import Simulator
from tests.conftest import auth, get_site, get_user, login

# --- audit log (FR 8.1) ---

def test_audit_visible_to_admin_and_coordinator(client, admin_token, coordinator_token):
    """Both staff roles can read the audit trail."""
    for token in (admin_token, coordinator_token):
        assert client.get("/api/v1/admin/audit", headers=auth(token)).status_code == 200


def test_audit_forbidden_for_operators_and_agronomist(client, school_op_token, agronomist_token):
    """Operators and agronomists get 403 on the audit trail."""
    for token in (school_op_token, agronomist_token):
        assert client.get("/api/v1/admin/audit", headers=auth(token)).status_code == 403


def test_audit_action_filter(client, admin_token):
    """Filtering by action returns only entries of that action."""
    res = client.get("/api/v1/admin/audit?action=login", headers=auth(admin_token))
    assert all(e["action"] == "login" for e in res.json())


def test_audit_pages_newest_first(client, admin_token):
    """Pages of the audit trail are newest first and do not overlap."""
    for _ in range(3):
        login(client, "agronomist")
    h = auth(admin_token)
    first = client.get("/api/v1/admin/audit?action=login&limit=2", headers=h).json()
    second = client.get("/api/v1/admin/audit?action=login&limit=2&offset=2", headers=h).json()
    assert len(first) == 2 and len(second) == 2  # 3 agronomist + 1 admin login
    assert first[0]["id"] > first[1]["id"] > second[0]["id"] > second[1]["id"]


def test_audit_limit_above_cap_is_rejected(client, admin_token):
    """A page size above the cap is a 422, not a silent truncation."""
    res = client.get("/api/v1/admin/audit?limit=1001", headers=auth(admin_token))
    assert res.status_code == 422


def test_audit_is_append_only_no_mutation_routes_exist(client, admin_token):
    """Business rule: no audit entry can be edited or deleted, even by
    admins. The API must not even have the routes."""
    # 405 (method not routed; the static-files catch-all only serves GET)
    # or 404 (no such path) both prove the mutation surface doesn't exist.
    h = auth(admin_token)
    assert client.delete("/api/v1/admin/audit", headers=h).status_code in (404, 405)
    assert client.delete("/api/v1/admin/audit/1", headers=h).status_code in (404, 405)
    assert client.patch("/api/v1/admin/audit/1", headers=h,
                        json={"detail": "x"}).status_code in (404, 405)
    assert client.post("/api/v1/admin/audit", headers=h,
                       json={"action": "fake"}).status_code in (404, 405)


# --- node health (FR 8.2) ---

def test_health_shows_offline_before_first_reading(client, school_op_token):
    """Before any reading every node is offline, and every role may see node health."""
    res = client.get("/api/v1/admin/health", headers=auth(school_op_token))
    assert res.status_code == 200  # any role: reliability is everyone's problem
    assert len(res.json()) == 5
    assert all(not n["online"] for n in res.json())


def test_health_online_after_tick_offline_after_silence(client, admin_token, seeded_db):
    """Nodes go online after a simulator tick and offline again once they fall silent."""
    Simulator().step(seeded_db)
    seeded_db.commit()
    res = client.get("/api/v1/admin/health", headers=auth(admin_token))
    assert all(n["online"] for n in res.json())

    # Silence one node beyond the freshness window: it must flag offline.
    site = get_site(seeded_db, "GSS Maroua")
    node = seeded_db.query(SensorNode).filter_by(site_id=site.id).one()
    node.last_seen = utcnow() - timedelta(hours=2)
    seeded_db.commit()
    res = client.get("/api/v1/admin/health", headers=auth(admin_token))
    by_site = {n["site_name"]: n["online"] for n in res.json()}
    assert by_site["GSS Maroua Bottle Farm"] is False
    assert by_site["EP Salak School Garden"] is True


# --- user management (FR 7.2) ---

def test_list_users_admin_only(client, admin_token, coordinator_token):
    """Only admins can list accounts; coordinators get 403."""
    assert client.get("/api/v1/admin/users", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/v1/admin/users", headers=auth(coordinator_token)).status_code == 403


def test_create_operator_with_full_profile(client, admin_token, seeded_db):
    """FR 7.2: assign role, language, channel, phone, email."""
    site = get_site(seeded_db, "Salak")
    res = client.post("/api/v1/admin/users", headers=auth(admin_token), json={
        "username": "new_op", "password": "pw123456", "name": "New Operator",
        "role": "cb_operator", "site_id": site.id, "phone": "+237699999999",
        "email": None, "language": "fr", "preferred_channel": "ussd"})
    assert res.status_code == 201
    assert res.json()["language"] == "fr"
    # And the new operator can actually log in.
    assert login(client, "new_op", "pw123456")


def test_create_duplicate_username_is_409(client, admin_token):
    """Creating a second account with a taken username is a 409."""
    payload = {"username": "dup", "password": "longenough", "name": "D", "role": "agronomist"}
    assert client.post("/api/v1/admin/users", headers=auth(admin_token),
                       json=payload).status_code == 201
    assert client.post("/api/v1/admin/users", headers=auth(admin_token),
                       json=payload).status_code == 409


def test_create_user_rejects_malformed_fields(client, admin_token):
    """Bad usernames, short passwords, empty names, phones without a country code, bad e-mails
    and unsupported languages are each a 422.
    """
    base = {"username": "valid_name", "password": "longenough", "name": "V",
            "role": "agronomist"}
    bad = [
        {"username": "No Spaces Or Caps"},
        {"username": "ab"},
        {"password": "short"},
        {"name": ""},
        {"phone": "650000001"},          # missing +country code
        {"email": "not-an-email"},
        {"language": "de"},
    ]
    for override in bad:
        res = client.post("/api/v1/admin/users", headers=auth(admin_token),
                          json={**base, **override})
        assert res.status_code == 422, override


def test_create_user_with_unknown_site_is_400(client, admin_token):
    """Assigning a new account to a site that does not exist is a 400."""
    res = client.post("/api/v1/admin/users", headers=auth(admin_token), json={
        "username": "ghost_op", "password": "longenough", "name": "G",
        "role": "school_operator", "site_id": "no-such-site"})
    assert res.status_code == 400
    assert res.json()["detail"] == "Unknown site_id"


def test_operator_roles_require_a_site_and_staff_roles_forbid_one(
        client, admin_token, seeded_db):
    """Operators must have a site and staff roles must not."""
    site = get_site(seeded_db, "Salak")
    h = auth(admin_token)
    no_site = {"username": "lonely_op", "password": "longenough", "name": "L",
               "role": "school_operator"}
    assert client.post("/api/v1/admin/users", headers=h, json=no_site).status_code == 422
    staff_with_site = {"username": "sited_agro", "password": "longenough", "name": "S",
                       "role": "agronomist", "site_id": site.id}
    assert client.post("/api/v1/admin/users", headers=h,
                       json=staff_with_site).status_code == 422


def test_reassign_operator_site(client, admin_token, seeded_db):
    """An admin can move an operator to another site."""
    users = client.get("/api/v1/admin/users", headers=auth(admin_token)).json()
    op = next(u for u in users if u["username"] == "school_op")
    salak = get_site(seeded_db, "Salak")
    res = client.patch(f"/api/v1/admin/users/{op['id']}",
                       headers=auth(admin_token), json={"site_id": salak.id})
    assert res.status_code == 200
    assert res.json()["site_id"] == salak.id


def test_update_user_validates_fields_and_site(client, admin_token):
    """Updates are validated like creation, including the site."""
    users = client.get("/api/v1/admin/users", headers=auth(admin_token)).json()
    op = next(u for u in users if u["username"] == "school_op")
    url, h = f"/api/v1/admin/users/{op['id']}", auth(admin_token)
    assert client.patch(url, headers=h, json={"phone": "12345"}).status_code == 422
    assert client.patch(url, headers=h, json={"email": "nope"}).status_code == 422
    assert client.patch(url, headers=h, json={"language": "xx"}).status_code == 422
    assert client.patch(url, headers=h, json={"site_id": "missing"}).status_code == 400


def test_deactivated_user_cannot_log_in_or_use_token(client, admin_token):
    """Deactivating an account blocks new sign-ins and the tokens it already had."""
    token_before = login(client, "school_op")
    users = client.get("/api/v1/admin/users", headers=auth(admin_token)).json()
    op = next(u for u in users if u["username"] == "school_op")
    client.patch(f"/api/v1/admin/users/{op['id']}",
                 headers=auth(admin_token), json={"active": False})
    # Fresh login refused...
    res = client.post("/api/v1/auth/login",
                      json={"username": "school_op", "password": "demo1234"})
    assert res.status_code == 401
    # ...and the pre-existing token is dead too.
    assert client.get("/api/v1/auth/me", headers=auth(token_before)).status_code == 401


def test_update_unknown_user_is_404(client, admin_token):
    """Updating an account that does not exist is a 404."""
    assert client.patch("/api/v1/admin/users/nope", headers=auth(admin_token),
                        json={"active": False}).status_code == 404


def test_user_creation_is_audited(client, admin_token):
    """Creating an account leaves an operator_created audit entry."""
    client.post("/api/v1/admin/users", headers=auth(admin_token), json={
        "username": "audited_op", "password": "longenough", "name": "A", "role": "agronomist"})
    res = client.get("/api/v1/admin/audit?action=operator_created", headers=auth(admin_token))
    assert any("audited_op" in e["detail"] for e in res.json())


# --- meta / static ---

def test_status_endpoint_is_public(client):
    """The status endpoint answers without signing in, for uptime checks."""
    res = client.get("/api/v1/status")
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_frontend_and_vendor_assets_served(client):
    """The dashboard, its script, styles and vendored Chart.js are served by the API."""
    home = client.get("/")
    assert home.status_code == 200
    assert "VertiBottle" in home.text
    assert client.get("/vendor/chart.umd.js").status_code == 200
    assert client.get("/app.js").status_code == 200
    assert client.get("/styles.css").status_code == 200
    # 3D digital-twin assets: the Three.js module and the twin renderer.
    assert client.get("/farm3d.js").status_code == 200
    assert client.get("/vendor/three.module.min.js").status_code == 200


def test_admin_can_unlock_a_locked_account(client, admin_token):
    """After too many failed sign-ins an admin can unlock the account and it works again."""
    from app.config import settings

    for _ in range(settings.LOGIN_MAX_FAILURES):
        client.post("/api/v1/auth/login",
                    json={"username": "school_op", "password": "wrong-password"})
    users = client.get("/api/v1/admin/users", headers=auth(admin_token)).json()
    op = next(u for u in users if u["username"] == "school_op")
    assert op["locked_until"] is not None

    res = client.post(f"/api/v1/admin/users/{op['id']}/unlock", headers=auth(admin_token))
    assert res.status_code == 200 and res.json()["locked_until"] is None
    assert login(client, "school_op")


def test_unlock_is_admin_only(client, coordinator_token, admin_token):
    """Coordinators cannot unlock accounts."""
    users = client.get("/api/v1/admin/users", headers=auth(admin_token)).json()
    op = next(u for u in users if u["username"] == "school_op")
    res = client.post(f"/api/v1/admin/users/{op['id']}/unlock",
                      headers=auth(coordinator_token))
    assert res.status_code == 403
    assert client.post("/api/v1/admin/users/nope/unlock",
                       headers=auth(admin_token)).status_code == 404


# --- organisation isolation ---

def test_user_management_stays_inside_the_organisation(client, other_org, seeded_db):
    """An admin sees and edits only their own organisation's accounts."""
    h = auth(login(client, "other_admin"))
    names = {u["username"] for u in client.get("/api/v1/admin/users", headers=h).json()}
    assert names == {"other_admin", "other_coord", "other_op"}

    pilot_op = get_user(seeded_db, "school_op")
    assert client.patch(f"/api/v1/admin/users/{pilot_op.id}", headers=h,
                        json={"active": False}).status_code == 404
    assert client.post(f"/api/v1/admin/users/{pilot_op.id}/unlock",
                       headers=h).status_code == 404

    pilot_site = get_site(seeded_db, "GSS Maroua")
    res = client.post("/api/v1/admin/users", headers=h, json={
        "username": "sneaky_op", "password": "longenough", "name": "S",
        "role": "school_operator", "site_id": pilot_site.id})
    assert res.status_code == 400


def test_node_health_lists_only_own_nodes(client, other_org):
    """Node health lists only the caller's organisation's nodes."""
    res = client.get("/api/v1/admin/health", headers=auth(login(client, "other_op")))
    assert [n["site_name"] for n in res.json()] == ["Other Co Greenhouse"]


def test_audit_entries_carry_their_organisation(client, seeded_db, other_org):
    """Audit entries record the organisation, for staff without a site as well as operators."""
    from app.models import AuditLog

    login(client, "other_coord")       # no site: org passed explicitly
    login(client, "school_op")          # operator of a pilot site
    rows = {r.actor: r.organisation_id for r in seeded_db.query(AuditLog)
            .filter(AuditLog.action == "login").all()}
    assert rows["other_coord"] == other_org.id
    assert rows["school_op"] == get_site(seeded_db, "GSS Maroua").organisation_id


def test_audit_log_shows_only_own_organisation(client, other_org):
    """The audit trail shows only the caller's organisation."""
    login(client, "school_op")
    entries = client.get("/api/v1/admin/audit?action=login",
                         headers=auth(login(client, "other_admin"))).json()
    assert {e["actor"] for e in entries} == {"other_admin"}


def test_phone_numbers_are_unique_among_active_accounts(client, admin_token, seeded_db):
    """A phone number already on an active account cannot be given to another, so USSD sign-in is
    unambiguous.
    """
    h = auth(admin_token)
    taken = "+237650000001"  # school_op
    res = client.post("/api/v1/admin/users", headers=h, json={
        "username": "copycat", "password": "longenough", "name": "C",
        "role": "agronomist", "phone": taken})
    assert res.status_code == 409

    agro = get_user(seeded_db, "agronomist")
    res = client.patch(f"/api/v1/admin/users/{agro.id}", headers=h, json={"phone": taken})
    assert res.status_code == 409

    # Once the original holder is deactivated the number can be reassigned.
    op = get_user(seeded_db, "school_op")
    client.patch(f"/api/v1/admin/users/{op.id}", headers=h, json={"active": False})
    res = client.patch(f"/api/v1/admin/users/{agro.id}", headers=h, json={"phone": taken})
    assert res.status_code == 200


def test_lifespan_respects_sim_enabled(monkeypatch, engine):
    """Booting with SIM_ENABLED=false starts maintenance but no simulator."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app import main
    from app.config import settings

    started = []
    monkeypatch.setattr(settings, "SIM_ENABLED", False)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "try_enable_timescale", lambda: False)
    monkeypatch.setattr(main.simulator, "start", lambda: started.append("sim"))
    monkeypatch.setattr(main.maintenance, "start", lambda: started.append("maintenance"))
    monkeypatch.setattr(main, "session_scope", lambda: Session(engine))
    with TestClient(main.app):
        pass
    assert started == ["maintenance"]


def test_readiness_probe(client, monkeypatch, engine):
    """The readiness probe reports ready when the database answers."""
    from app import main

    monkeypatch.setattr(main, "engine", engine)
    assert client.get("/api/v1/ready").json() == {"ready": True}


def test_metrics_endpoint(client, monkeypatch, SessionFactory, seeded_db):
    """The metrics page has the site gauge and counts requests by method and status."""
    from app import main

    monkeypatch.setattr(main, "session_scope", lambda: SessionFactory())
    client.get("/api/v1/status")
    body = client.get("/metrics").text
    assert "vertibottle_sites_active" in body
    assert 'vertibottle_http_requests_total{method="GET",status="2xx"}' in body


def test_audit_csv_export(client, admin_token):
    """The audit CSV has a header row and leaves out per-reading entries."""
    from tests.conftest import auth

    res = client.get("/api/v1/admin/audit.csv", headers=auth(admin_token))
    assert res.status_code == 200 and res.text.startswith("time,actor,action")
    assert ",reading," not in res.text


def test_audit_csv_has_a_header_and_file_name(client, admin_token):
    """The audit CSV starts with its header and downloads as vertibottle_audit.csv."""
    res = client.get("/api/v1/admin/audit.csv", headers=auth(admin_token))
    assert res.text.splitlines()[0] == "time,actor,action,detail,site_id"
    assert "vertibottle_audit.csv" in res.headers["content-disposition"]


def test_audit_csv_filters_by_action(client, admin_token):
    """With an action, only those entries are included."""
    res = client.get("/api/v1/admin/audit.csv?action=login", headers=auth(admin_token))
    rows = res.text.splitlines()[1:]
    assert rows and all(",login," in r for r in rows)


def test_audit_csv_is_for_admins_and_coordinators(client, coordinator_token, school_op_token):
    """Coordinators can download the audit CSV; operators cannot."""
    assert client.get("/api/v1/admin/audit.csv",
                      headers=auth(coordinator_token)).status_code == 200
    assert client.get("/api/v1/admin/audit.csv",
                      headers=auth(school_op_token)).status_code == 403


def test_audit_csv_leaves_out_readings(client, admin_token, seeded_db):
    """Per-reading audit entries are not exported."""
    from app import audit
    audit.log(seeded_db, "node", "reading", "ph 6.1", organisation_id=get_user(
        seeded_db, "admin").organisation_id)
    seeded_db.commit()
    res = client.get("/api/v1/admin/audit.csv", headers=auth(admin_token))
    assert ",reading," not in res.text


def test_audit_csv_only_covers_own_organisation(client, admin_token, other_org):
    """Another organisation's CSV has none of this organisation's entries."""
    h = auth(login(client, "other_admin"))
    rows = client.get("/api/v1/admin/audit.csv", headers=h).text.splitlines()[1:]
    assert all(",admin," not in r for r in rows)
