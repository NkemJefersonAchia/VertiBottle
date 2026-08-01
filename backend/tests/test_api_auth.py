"""Black-box tests of the auth contract. Only the HTTP surface is used;
assertions are against documented behaviour (docs/API.md), not internals."""

from tests.conftest import auth, login


def test_login_returns_token_and_user(client):
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "demo1234"})
    assert res.status_code == 200
    body = res.json()
    assert body["token"]
    assert body["user"]["username"] == "admin"
    assert body["user"]["role"] == "admin"
    assert "password_hash" not in body["user"]  # never leak hashes


def test_login_wrong_password_is_401(client):
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "wrong"})
    assert res.status_code == 401


def test_login_unknown_user_is_401(client):
    res = client.post("/api/v1/auth/login",
                      json={"username": "ghost", "password": "demo1234"})
    assert res.status_code == 401


def test_login_missing_fields_is_422(client):
    assert client.post("/api/v1/auth/login", json={"username": "admin"}).status_code == 422


def test_all_five_roles_can_log_in(client):
    for username in ("school_op", "cb_op", "coordinator", "agronomist", "admin"):
        assert login(client, username)


def test_me_returns_current_user(client, school_op_token):
    res = client.get("/api/v1/auth/me", headers=auth(school_op_token))
    assert res.status_code == 200
    assert res.json()["username"] == "school_op"


def test_protected_endpoint_without_token_is_401(client):
    assert client.get("/api/v1/sites").status_code == 401


def test_protected_endpoint_with_garbage_token_is_401(client):
    assert client.get("/api/v1/sites", headers=auth("not-a-real-token")).status_code == 401


def test_login_is_audited(client, admin_token):
    res = client.get("/api/v1/admin/audit?action=login", headers=auth(admin_token))
    assert res.status_code == 200
    assert any(e["actor"] == "admin" for e in res.json())


def test_oversized_login_fields_are_rejected_before_hashing(client):
    res = client.post("/api/v1/auth/login",
                      json={"username": "admin", "password": "x" * 10_000})
    assert res.status_code == 422


def test_short_wrong_credentials_still_get_generic_401(client):
    res = client.post("/api/v1/auth/login", json={"username": "a", "password": "b"})
    assert res.status_code == 401


def test_token_expires_after_ttl(client, seeded_db, monkeypatch):
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow

    token = login(client, "school_op")
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 200

    row = seeded_db.get(AuthToken, token)
    row.created_at = utcnow() - timedelta(hours=settings.TOKEN_TTL_HOURS, minutes=1)
    seeded_db.commit()
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401

    # TTL of 0 disables expiry.
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 0)
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 200


def test_logout_revokes_only_the_current_token(client):
    first = login(client, "school_op")
    second = login(client, "school_op")
    assert client.post("/api/v1/auth/logout", headers=auth(first)).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth(first)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth(second)).status_code == 200


def test_logout_requires_a_valid_token(client):
    assert client.post("/api/v1/auth/logout").status_code == 401
