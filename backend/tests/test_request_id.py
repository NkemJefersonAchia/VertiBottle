"""Request-ID middleware: generated, echoed, and caller-supplied ids."""


def test_response_carries_a_generated_request_id(client):
    res = client.get("/api/v1/status")
    rid = res.headers["X-Request-ID"]
    assert len(rid) == 32
    assert client.get("/api/v1/status").headers["X-Request-ID"] != rid


def test_caller_supplied_request_id_is_echoed(client):
    res = client.get("/api/v1/status", headers={"X-Request-ID": "frontend-abc.123"})
    assert res.headers["X-Request-ID"] == "frontend-abc.123"


def test_unsafe_request_id_is_replaced(client):
    res = client.get("/api/v1/status", headers={"X-Request-ID": "bad id\twith spaces"})
    assert res.headers["X-Request-ID"] != "bad id\twith spaces"
    assert len(res.headers["X-Request-ID"]) == 32
