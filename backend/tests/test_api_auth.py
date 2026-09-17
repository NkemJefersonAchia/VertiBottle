"""Black-box tests of the auth contract. Only the HTTP surface is used;
assertions are against documented behaviour (docs/API.md), not internals."""

from app.security import token_digest
from tests.conftest import auth, login


def test_login_returns_token_and_user(client):
    """Signing in returns a token and the account it belongs to."""
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "demo1234"})
    assert res.status_code == 200
    body = res.json()
    assert body["token"]
    assert body["user"]["username"] == "admin"
    assert body["user"]["role"] == "admin"
    assert "password_hash" not in body["user"]  # never leak hashes


def test_login_wrong_password_is_401(client):
    """A wrong password is a 401."""
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "wrong"})
    assert res.status_code == 401


def test_login_unknown_user_is_401(client):
    """An unknown username gets the same 401 as a wrong password."""
    res = client.post("/api/v1/auth/login",
                      json={"username": "ghost", "password": "demo1234"})
    assert res.status_code == 401


def test_login_missing_fields_is_422(client):
    """A sign-in without a password is a 422."""
    assert client.post("/api/v1/auth/login", json={"username": "admin"}).status_code == 422


def test_all_five_roles_can_log_in(client):
    """Every seeded role can sign in with the demo password."""
    for username in ("school_op", "cb_op", "coordinator", "agronomist", "admin"):
        assert login(client, username)


def test_me_returns_current_user(client, school_op_token):
    """/auth/me returns the account behind the token."""
    res = client.get("/api/v1/auth/me", headers=auth(school_op_token))
    assert res.status_code == 200
    assert res.json()["username"] == "school_op"


def test_protected_endpoint_without_token_is_401(client):
    """Protected endpoints refuse requests with no token."""
    assert client.get("/api/v1/sites").status_code == 401


def test_protected_endpoint_with_garbage_token_is_401(client):
    """Protected endpoints refuse a token that was never issued."""
    assert client.get("/api/v1/sites", headers=auth("not-a-real-token")).status_code == 401


def test_login_is_audited(client, admin_token):
    """Each sign-in leaves a login audit entry."""
    res = client.get("/api/v1/admin/audit?action=login", headers=auth(admin_token))
    assert res.status_code == 200
    assert any(e["actor"] == "admin" for e in res.json())


def test_oversized_login_fields_are_rejected_before_hashing(client):
    """A huge password is refused by validation before any hashing work is done."""
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "x" * 10_000})
    assert res.status_code == 422


def test_short_wrong_credentials_still_get_generic_401(client):
    """Too-short credentials get the generic 401 rather than a validation error."""
    res = client.post("/api/v1/auth/login", json={"username": "a", "password": "b"})
    assert res.status_code == 401


def test_token_expires_after_ttl(client, seeded_db, monkeypatch):
    """A sign-in token stops working once it is older than TOKEN_TTL_HOURS."""
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow

    token = login(client, "school_op")
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 200

    row = seeded_db.get(AuthToken, token_digest(token))
    row.created_at = utcnow() - timedelta(hours=settings.TOKEN_TTL_HOURS, minutes=1)
    seeded_db.commit()
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401

    # TTL of 0 disables expiry.
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 0)
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 200


def test_logout_revokes_only_the_current_token(client):
    """Signing out ends this session only; other sessions of the same account keep working."""
    first = login(client, "school_op")
    second = login(client, "school_op")
    assert client.post("/api/v1/auth/logout", headers=auth(first)).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth(first)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth(second)).status_code == 200


def test_logout_requires_a_valid_token(client):
    """Signing out without a token is a 401."""
    assert client.post("/api/v1/auth/logout").status_code == 401


def _bad_login(client, username="school_op"):
    """Try to sign in with a wrong password."""
    return client.post("/api/v1/auth/login",
                       json={"username": username, "password": "wrong-password"})


def test_account_locks_after_repeated_failures(client):
    """After LOGIN_MAX_FAILURES wrong passwords the account is locked, even for the right
    password.
    """
    from app.config import settings

    for _ in range(settings.LOGIN_MAX_FAILURES):
        assert _bad_login(client).status_code == 401
    # Locked: even the right password is refused for now.
    res = client.post("/api/v1/auth/login",
                      json={"username": "school_op", "password": "demo1234"})
    assert res.status_code == 429
    # Other accounts are unaffected.
    assert login(client, "cb_op")


def test_successful_login_resets_the_failure_count(client):
    """A successful sign-in clears the count of earlier failures."""
    from app.config import settings

    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        _bad_login(client)
    assert login(client, "school_op")
    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        _bad_login(client)
    assert login(client, "school_op")  # count restarted, so still not locked


def test_lock_expires(client, seeded_db):
    """A locked account can sign in again once the lockout window has passed."""
    from datetime import timedelta

    from app.config import settings
    from app.models import User, utcnow

    for _ in range(settings.LOGIN_MAX_FAILURES):
        _bad_login(client)
    user = seeded_db.query(User).filter_by(username="school_op").one()
    seeded_db.refresh(user)
    user.locked_until = utcnow() - timedelta(seconds=1)
    seeded_db.commit()
    assert login(client, "school_op")


def test_lockout_is_audited(client, admin_token):
    """A lockout leaves a login_locked audit entry."""
    from app.config import settings

    for _ in range(settings.LOGIN_MAX_FAILURES):
        _bad_login(client)
    res = client.get("/api/v1/admin/audit?action=login_locked", headers=auth(admin_token))
    assert "school_op" in res.json()[0]["detail"]


def test_change_password_signs_out_other_sessions(client, seeded_db):
    """Changing your password needs the current one and signs out your other sessions."""
    from tests.conftest import auth, login

    first, second = login(client, "admin"), login(client, "admin")
    url = "/api/v1/auth/password"
    assert client.post(url, headers=auth(first), json={
        "current_password": "wrong", "new_password": "newpass123"}).status_code == 400
    assert client.post(url, headers=auth(first), json={
        "current_password": "demo1234", "new_password": "newpass123"}).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth(first)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth(second)).status_code == 401
    login(client, "admin", "newpass123")


def test_update_own_profile(client, seeded_db):
    """You can set your own language and quiet hours."""
    from tests.conftest import auth, login

    h = auth(login(client, "admin"))
    res = client.patch("/api/v1/auth/me", headers=h, json={"language": "fr", "quiet_start": 22,
                                                           "quiet_end": 6})
    assert res.status_code == 200 and res.json()["language"] == "fr"
    assert client.patch("/api/v1/auth/me", headers=h, json={"role": "admin"}).json()["role"]


def test_sessions_list_and_revoke(client, seeded_db):
    """Your sessions are listed with the current one marked, and another can be signed out."""
    from tests.conftest import auth, login

    a, b = login(client, "admin"), login(client, "admin")
    sessions = client.get("/api/v1/auth/sessions", headers=auth(a)).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])
    assert client.delete(f"/api/v1/auth/sessions/{other['id']}", headers=auth(a)).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth(b)).status_code == 401


def test_admin_password_reset(client, seeded_db):
    """An admin reset returns a temporary password the user can sign in with."""
    from app.models import User
    from tests.conftest import auth, login

    target = seeded_db.query(User).filter_by(username="coordinator").one()
    res = client.post(f"/api/v1/admin/users/{target.id}/reset-password",
                      headers=auth(login(client, "admin")))
    login(client, "coordinator", res.json()["temporary_password"])


def test_personal_api_token_outlives_session_ttl(client, seeded_db, monkeypatch):
    """A personal API token keeps working past the sign-in session lifetime."""
    from app.config import settings
    from tests.conftest import auth, login

    res = client.post("/api/v1/auth/tokens", headers=auth(login(client, "admin")),
                      json={"name": "spreadsheet sync", "days": 30})
    raw = res.json()["token"]
    assert raw.startswith("vbt_")
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 0.0000001)
    assert client.get("/api/v1/auth/me", headers=auth(raw)).status_code == 200


def test_api_token_has_prefix_and_expiry(client, admin_token):
    """API tokens start with vbt_ and expire after the days given."""
    res = client.post("/api/v1/auth/tokens", headers=auth(admin_token),
                      json={"name": "sheet sync", "days": 30})
    body = res.json()
    assert res.status_code == 201 and body["token"].startswith("vbt_")
    assert body["name"] == "sheet sync" and body["expires_at"]


def test_api_token_can_be_made_without_expiry(client, admin_token):
    """With days set to null the token never expires."""
    body = client.post("/api/v1/auth/tokens", headers=auth(admin_token),
                       json={"name": "gateway", "days": None}).json()
    assert body["expires_at"] is None


def test_api_token_authenticates_requests(client, admin_token):
    """An API token can be used like a session token."""
    raw = client.post("/api/v1/auth/tokens", headers=auth(admin_token),
                      json={"name": "script"}).json()["token"]
    assert client.get("/api/v1/auth/me", headers=auth(raw)).json()["username"] == "admin"


def test_api_token_is_listed_by_name(client, admin_token):
    """API tokens appear among your sessions with their name."""
    client.post("/api/v1/auth/tokens", headers=auth(admin_token), json={"name": "backup job"})
    sessions = client.get("/api/v1/auth/sessions", headers=auth(admin_token)).json()
    assert "backup job" in {s["name"] for s in sessions}


def test_api_token_validation(client, admin_token):
    """A blank name, or a lifetime outside 1 to 3650 days, is a 422."""
    for bad in ({"name": ""}, {"name": "x", "days": 0}, {"name": "x", "days": 3651}):
        assert client.post("/api/v1/auth/tokens", headers=auth(admin_token),
                           json=bad).status_code == 422


def test_api_token_creation_is_audited(client, admin_token):
    """Creating a token leaves an api_token_created audit entry with its name."""
    client.post("/api/v1/auth/tokens", headers=auth(admin_token), json={"name": "pi gateway"})
    res = client.get("/api/v1/admin/audit?action=api_token_created", headers=auth(admin_token))
    assert any(e["detail"] == "pi gateway" for e in res.json())


def test_change_password_needs_the_current_one(client, school_op_token):
    """A wrong current password is a 400."""
    res = client.post("/api/v1/auth/password", headers=auth(school_op_token),
                      json={"current_password": "nope", "new_password": "fresh-pass-99"})
    assert res.status_code == 400


def test_new_password_must_differ(client, school_op_token):
    """Reusing the current password as the new one is a 400."""
    res = client.post("/api/v1/auth/password", headers=auth(school_op_token),
                      json={"current_password": "demo1234", "new_password": "demo1234"})
    assert res.status_code == 400


def test_new_password_works_and_old_one_does_not(client, school_op_token):
    """After a change the new password signs in and the old one is refused."""
    client.post("/api/v1/auth/password", headers=auth(school_op_token),
                json={"current_password": "demo1234", "new_password": "fresh-pass-99"})
    assert client.post("/api/v1/auth/login", json={
        "username": "school_op", "password": "demo1234"}).status_code == 401
    assert login(client, "school_op", "fresh-pass-99")


def test_password_change_is_audited(client, school_op_token, admin_token):
    """A password change leaves a password_changed audit entry."""
    client.post("/api/v1/auth/password", headers=auth(school_op_token),
                json={"current_password": "demo1234", "new_password": "fresh-pass-99"})
    res = client.get("/api/v1/admin/audit?action=password_changed", headers=auth(admin_token))
    assert [e["actor"] for e in res.json()] == ["school_op"]


def test_profile_update_is_audited_with_field_names(client, school_op_token, admin_token):
    """A profile edit is audited with the names of the fields changed, not their values."""
    client.patch("/api/v1/auth/me", headers=auth(school_op_token),
                 json={"language": "fr", "quiet_start": 22, "quiet_end": 6})
    (entry,) = client.get("/api/v1/admin/audit?action=profile_updated",
                          headers=auth(admin_token)).json()
    assert entry["detail"] == "language, quiet_end, quiet_start"


def test_empty_profile_update_changes_nothing(client, school_op_token, admin_token):
    """An edit with no fields is accepted and not audited."""
    assert client.patch("/api/v1/auth/me", headers=auth(school_op_token),
                        json={}).status_code == 200
    assert client.get("/api/v1/admin/audit?action=profile_updated",
                      headers=auth(admin_token)).json() == []


def test_profile_update_cannot_change_role(client, school_op_token):
    """The role is ignored in a profile edit; it stays the admin's call."""
    res = client.patch("/api/v1/auth/me", headers=auth(school_op_token),
                       json={"role": "admin"})
    assert res.json()["role"] == "school_operator"


def test_quiet_hours_must_be_real_hours(client, school_op_token):
    """Quiet hours are 0 to 23."""
    for bad in ({"quiet_start": 24}, {"quiet_end": -1}):
        assert client.patch("/api/v1/auth/me", headers=auth(school_op_token),
                            json=bad).status_code == 422


def test_revoking_needs_at_least_eight_characters(client, school_op_token):
    """A session id shorter than 8 characters is refused, so one guess cannot match many."""
    sid = client.get("/api/v1/auth/sessions", headers=auth(school_op_token)).json()[0]["id"]
    res = client.delete(f"/api/v1/auth/sessions/{sid[:4]}", headers=auth(school_op_token))
    assert res.status_code == 404


def test_current_session_is_marked(client, school_op_token):
    """Exactly one session in the list is the one making the request."""
    login(client, "school_op")
    sessions = client.get("/api/v1/auth/sessions", headers=auth(school_op_token)).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1


def test_password_reset_signs_out_and_unlocks(client, admin_token, school_op_token, seeded_db):
    """A reset signs the user out everywhere and clears any lockout."""
    from tests.conftest import get_user
    user = get_user(seeded_db, "school_op")
    user.failed_logins = 5
    seeded_db.commit()
    client.post(f"/api/v1/admin/users/{user.id}/reset-password", headers=auth(admin_token))
    assert client.get("/api/v1/auth/me", headers=auth(school_op_token)).status_code == 401
    seeded_db.expire_all()
    assert get_user(seeded_db, "school_op").failed_logins == 0


def test_password_reset_is_admin_only(client, coordinator_token, seeded_db):
    """Coordinators cannot reset passwords."""
    from tests.conftest import get_user
    uid = get_user(seeded_db, "school_op").id
    assert client.post(f"/api/v1/admin/users/{uid}/reset-password",
                       headers=auth(coordinator_token)).status_code == 403
