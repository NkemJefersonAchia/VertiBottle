"""The shared error envelope: detail + code + request_id on every error."""

from tests.conftest import auth


def test_not_found_has_code_and_request_id(client, admin_token):
    """A 404 carries the detail, a not_found code and the request id from the header."""
    res = client.get("/api/v1/sites/does-not-exist", headers=auth(admin_token))
    body = res.json()
    assert res.status_code == 404
    assert body["detail"] == "Site not found"
    assert body["code"] == "not_found"
    assert body["request_id"] == res.headers["X-Request-ID"]


def test_unauthorized_and_forbidden_codes(client, school_op_token):
    """401 and 403 have their own codes."""
    assert client.get("/api/v1/sites").json()["code"] == "unauthorized"
    res = client.get("/api/v1/admin/users", headers=auth(school_op_token))
    assert res.json()["code"] == "forbidden"


def test_validation_errors_keep_the_field_list(client, admin_token):
    """Validation errors keep FastAPI's field list."""
    res = client.get("/api/v1/alerts?limit=0", headers=auth(admin_token))
    body = res.json()
    assert body["code"] == "validation_error"
    assert isinstance(body["detail"], list)
    assert body["detail"][0]["loc"] == ["query", "limit"]


def test_unknown_route_uses_the_envelope(client):
    """Unknown routes use the same error body."""
    res = client.get("/api/v1/no-such-endpoint")
    assert res.status_code == 404
    assert res.json()["code"] == "not_found"


def test_unexpected_errors_are_logged_and_hidden(client, admin_token, monkeypatch, caplog):
    """A crash is logged with details but the client sees only a generic 500."""
    import logging

    from fastapi.testclient import TestClient

    from app.main import app
    from app.routers import sites

    def boom(*args, **kwargs):
        """Fail with a message the client must never see."""
        raise RuntimeError("secret internals")

    monkeypatch.setattr(sites, "_open_alerts_by_site", boom)
    quiet = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="vertibottle.errors"):
        res = quiet.get("/api/v1/sites", headers=auth(admin_token))
    assert res.status_code == 500
    body = res.json()
    assert body == {"detail": "Internal server error", "code": "internal_error",
                    "request_id": body["request_id"]}
    assert "secret internals" not in res.text
    assert body["request_id"] and body["request_id"] == res.headers["X-Request-ID"]
    assert any("unhandled error" in r.getMessage() for r in caplog.records)


def test_validation_errors_never_echo_the_submitted_value(client, admin_token):
    """A rejected password is not echoed back in the 422."""
    secret = "tiny"
    res = client.post("/api/v1/admin/users", headers=auth(admin_token), json={
        "username": "echo_test", "password": secret, "name": "E", "role": "agronomist"})
    assert res.status_code == 422
    assert secret not in res.text
    assert {"loc", "msg", "type"} <= set(res.json()["detail"][0])
