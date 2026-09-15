"""Unit tests for device key issue, verification and revocation."""

from app.device_auth import KEY_PREFIX, digest, issue_key, revoke_key
from app.models import SensorNode


def test_issued_key_is_stored_only_as_a_digest():
    """Only the digest and a short prefix of a key are stored."""
    node = SensorNode()
    key = issue_key(node)
    assert key.startswith(KEY_PREFIX) and len(key) > 40
    assert node.key_hash == digest(key) and key not in node.key_hash
    assert key.startswith(node.key_prefix)


def test_reissuing_replaces_the_key():
    """Issuing again replaces the old key."""
    node = SensorNode()
    first = issue_key(node)
    second = issue_key(node)
    assert first != second and node.key_hash == digest(second)


def test_revoke_clears_everything():
    """Revoking clears the stored key."""
    node = SensorNode()
    issue_key(node)
    revoke_key(node)
    assert node.key_hash is None and node.key_prefix is None


def test_key_prefix_shows_only_the_start():
    """The stored prefix is the key's first characters, enough to tell keys apart."""
    node = SensorNode()
    key = issue_key(node)
    assert node.key_prefix == key[:len(KEY_PREFIX) + 6] and len(node.key_prefix) == 10


def test_issuing_records_when():
    """Issuing a key records when it was issued."""
    node = SensorNode()
    issue_key(node)
    assert node.key_created_at is not None


def test_malformed_device_key_is_refused(client):
    """A key without the vbk_ prefix is refused before any lookup."""
    res = client.post("/api/v1/ingest", headers={"X-Device-Key": "abc123"},
                      json={"readings": [{"parameter": "ph", "value": 6.0}]})
    assert res.status_code == 401 and "malformed" in res.json()["detail"]
