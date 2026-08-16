"""Authentication and role-based access control.

Passwords are PBKDF2-HMAC-SHA256 hashed (stdlib only; the SRS asks for
bcrypt cost >= 12 in production — noted as a divergence in ARCHITECTURE.md).
Login mints an opaque random bearer token stored in the auth_tokens table.

RBAC is enforced here at the API layer, not just hidden in the UI, per SRS
5.4: 'Authorisation is role-based access control ... enforced at the API
layer not just the user interface.'
"""

import hashlib
import os
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import AuthToken, Role, User, ensure_utc, utcnow

_SCHEME = "pbkdf2_sha256"
# Hashes written before the iteration count was stored in the hash itself
# ("<salt>$<digest>") all used this many rounds.
_LEGACY_ITERATIONS = 200_000


def hash_password(password: str, iterations: int | None = None) -> str:
    """Return "pbkdf2_sha256$<iterations>$<salt hex>$<digest hex>"."""
    rounds = iterations or settings.PASSWORD_HASH_ITERATIONS
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"{_SCHEME}${rounds}${salt.hex()}${digest.hex()}"


def _parse(stored: str) -> tuple[int, bytes, str] | None:
    """Split a stored hash into (rounds, salt, hex digest). Accepts the current scheme and the
    older salt$digest form; None for anything else.
    """
    parts = stored.split("$")
    try:
        if len(parts) == 4 and parts[0] == _SCHEME:
            return int(parts[1]), bytes.fromhex(parts[2]), parts[3]
        if len(parts) == 2:
            return _LEGACY_ITERATIONS, bytes.fromhex(parts[0]), parts[1]
    except ValueError:
        return None
    return None


def verify_password(password: str, stored: str) -> bool:
    """Check a password against its stored hash in constant time."""
    parsed = _parse(stored)
    if parsed is None:
        return False
    rounds, salt, digest_hex = parsed
    if rounds <= 0:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return secrets.compare_digest(digest.hex(), digest_hex)


def token_digest(token: str) -> str:
    """Tokens are stored only as their SHA-256, so a copy of the database
    (a backup, a leaked dump) cannot be used to sign in as anyone."""
    return hashlib.sha256(token.encode()).hexdigest()


def request_token_digest(request: Request) -> str:
    """Digest of the bearer token on this request, to find the caller's own session."""
    return token_digest(request.headers.get("Authorization", "").removeprefix("Bearer "))


def create_token(db: Session, user: User) -> str:
    """Start a sign-in session and return its token. Only the digest is stored. Caller commits."""
    token = secrets.token_hex(32)
    db.add(AuthToken(token=token_digest(token), user_id=user.id))
    return token


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """FastAPI dependency: the active user behind the bearer token, or 401."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Missing bearer token")
    row = db.scalar(select(AuthToken).where(
        AuthToken.token == token_digest(auth.removeprefix("Bearer "))))
    if row is None or not row.user.active or token_expired(row):
        raise HTTPException(401, "Invalid or expired token")
    return row.user


def token_expired(row: AuthToken) -> bool:
    """True if the token is past its expiry: personal API tokens by their own date, sign-in
    sessions by TOKEN_TTL_HOURS.
    """
    if row.name is not None:  # personal API token: its own expiry, or none
        return row.expires_at is not None and ensure_utc(row.expires_at) < utcnow()
    ttl = settings.TOKEN_TTL_HOURS
    if not ttl:
        return False
    return utcnow() - ensure_utc(row.created_at) > timedelta(hours=ttl)


def purge_expired_tokens(db: Session) -> int:
    """Delete tokens past their TTL. They are already refused at request
    time; this only keeps the table from growing forever. Caller commits."""
    ttl = settings.TOKEN_TTL_HOURS
    if not ttl:
        return 0
    now = utcnow()
    cutoff = now - timedelta(hours=ttl)
    sessions = db.execute(delete(AuthToken).where(AuthToken.name.is_(None),
                                                  AuthToken.created_at < cutoff)).rowcount
    personal = db.execute(delete(AuthToken).where(AuthToken.name.is_not(None),
                                                  AuthToken.expires_at < now)).rowcount
    return sessions + personal


def require_roles(*roles: Role):
    """Dependency factory: allow only the given roles through."""

    def checker(user: User = Depends(current_user)) -> User:
        """403 unless the signed-in user has one of the allowed roles."""
        if user.role not in roles:
            raise HTTPException(403, f"Requires role: {', '.join(r.value for r in roles)}")
        return user

    return checker


# Common role groups, named for readability at the router layer.
ANY_USER = Depends(current_user)
ADMIN_ONLY = Depends(require_roles(Role.admin))
THRESHOLD_MANAGERS = Depends(require_roles(Role.admin, Role.coordinator))
