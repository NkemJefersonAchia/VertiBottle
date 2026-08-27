"""Request-ID middleware: generated, echoed, and caller-supplied ids."""


def test_response_carries_a_generated_request_id(client):
    """Each response gets a fresh 32-character request id."""
    res = client.get("/api/v1/status")
    rid = res.headers["X-Request-ID"]
    assert len(rid) == 32
    assert client.get("/api/v1/status").headers["X-Request-ID"] != rid


def test_caller_supplied_request_id_is_echoed(client):
    """A safe request id from the caller is echoed back."""
    res = client.get("/api/v1/status", headers={"X-Request-ID": "frontend-abc.123"})
    assert res.headers["X-Request-ID"] == "frontend-abc.123"


def test_unsafe_request_id_is_replaced(client):
    """An id with spaces or control characters is replaced, so logs stay clean."""
    res = client.get("/api/v1/status", headers={"X-Request-ID": "bad id\twith spaces"})
    assert res.headers["X-Request-ID"] != "bad id\twith spaces"
    assert len(res.headers["X-Request-ID"]) == 32


def test_api_requests_are_access_logged_with_their_id(client, caplog):
    """API requests are access-logged with their id; static files are not."""
    import logging

    with caplog.at_level(logging.INFO, logger="vertibottle.access"):
        res = client.get("/api/v1/status", headers={"X-Request-ID": "trace-1"})
        client.get("/styles.css")
    lines = [r for r in caplog.records if r.name == "vertibottle.access"]
    assert len(lines) == 1  # static asset not logged
    rec = lines[0]
    assert rec.path == "/api/v1/status" and rec.status == 200
    assert rec.duration_ms >= 0
    assert res.headers["X-Request-ID"] == "trace-1"
