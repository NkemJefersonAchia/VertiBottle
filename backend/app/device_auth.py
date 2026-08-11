"""Authentication for sensor nodes (machine-to-machine).

A node presents `X-Device-Key: vbk_<random>`. Keys are issued once by an
admin, shown once, and stored only as a SHA-256 digest. A node can only
ever write readings for its own site.
"""

import hashlib
import secrets

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import SensorNode, utcnow

KEY_PREFIX = "vbk_"


def digest(key: str) -> str:
    """SHA-256 of a device key. Only this digest is stored, so a database leak does not expose
    working keys.
    """
    return hashlib.sha256(key.encode()).hexdigest()


def issue_key(node: SensorNode) -> str:
    """Give the node a fresh key, replacing any previous one (which stops
    working immediately). Returns the plaintext; it is not stored."""
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    node.key_hash = digest(key)
    node.key_prefix = key[:len(KEY_PREFIX) + 6]
    node.key_created_at = utcnow()
    return key


def revoke_key(node: SensorNode) -> None:
    """Clear the node's key so it can no longer post readings. Caller commits."""
    node.key_hash = node.key_prefix = node.key_created_at = None


def current_node(x_device_key: str = Header(default="", alias="X-Device-Key"),
                 db: Session = Depends(get_db)) -> SensorNode:
    """FastAPI dependency for device endpoints: resolve the X-Device-Key header to its node. 401 for
    a missing or unknown key, 403 when the node's site is deactivated.
    """
    if not x_device_key.startswith(KEY_PREFIX):
        raise HTTPException(401, "Missing or malformed device key")
    node = db.scalar(select(SensorNode).where(SensorNode.key_hash == digest(x_device_key)))
    if node is None:
        raise HTTPException(401, "Unknown device key")
    if not node.site.active:
        raise HTTPException(403, "This node's site is deactivated")
    return node
