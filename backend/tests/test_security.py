"""White-box unit tests for password hashing and token minting."""

from app.models import Organisation, Role, User
from app.security import create_token, hash_password, token_digest, verify_password


def test_hash_is_salted_and_not_plaintext():
    """Hashes never contain the password and differ each time thanks to the salt."""
    h1 = hash_password("demo1234")
    h2 = hash_password("demo1234")
    assert "demo1234" not in h1
    assert h1 != h2  # fresh salt every time


def test_verify_roundtrip():
    """A password verifies against its own hash."""
    stored = hash_password("s3cret!")
    assert verify_password("s3cret!", stored)


def test_verify_rejects_wrong_password():
    """Near misses and empty passwords do not verify."""
    stored = hash_password("s3cret!")
    assert not verify_password("s3cret", stored)
    assert not verify_password("", stored)


def test_verify_rejects_malformed_stored_hash():
    # A corrupted DB value must fail closed, not crash.
    """A corrupted stored hash fails closed instead of crashing."""
    assert not verify_password("anything", "not-a-valid-hash")
    assert not verify_password("anything", "")


def test_tokens_are_unique_and_long(db):
    """Session tokens are unique and long."""
    user = User(username="u", password_hash="x", name="U", role=Role.admin,
                organisation=Organisation(name="Org"))
    db.add(user)
    db.flush()
    t1 = create_token(db, user)
    t2 = create_token(db, user)
    assert t1 != t2
    assert len(t1) == 64  # 32 random bytes, hex


def test_hash_records_scheme_and_iterations():
    """A hash records its scheme, iteration count, salt and digest."""
    stored = hash_password("s3cret!", iterations=1_000)
    scheme, rounds, salt, digest = stored.split("$")
    assert scheme == "pbkdf2_sha256"
    assert rounds == "1000"
    assert len(salt) == 32 and len(digest) == 64


def test_verify_uses_the_iteration_count_stored_in_the_hash():
    """Verification uses the stored iteration count, so a tampered count fails."""
    stored = hash_password("s3cret!", iterations=1_000)
    assert verify_password("s3cret!", stored)
    tampered = stored.replace("$1000$", "$1001$")
    assert not verify_password("s3cret!", tampered)


def test_legacy_two_part_hashes_still_verify():
    # Accounts created before the format change stored "<salt>$<digest>"
    # at 200k rounds; those users must still be able to log in.
    """Hashes in the older salt$digest form still verify, so older accounts can sign in."""
    import hashlib

    salt = bytes(range(16))
    digest = hashlib.pbkdf2_hmac("sha256", b"demo1234", salt, 200_000)
    legacy = f"{salt.hex()}${digest.hex()}"
    assert verify_password("demo1234", legacy)
    assert not verify_password("demo12345", legacy)


def test_verify_rejects_unknown_scheme_and_bad_rounds():
    """Unknown schemes and bad iteration counts fail."""
    assert not verify_password("x", "md5$1000$00$00")
    assert not verify_password("x", "pbkdf2_sha256$abc$00$00")
    assert not verify_password("x", "pbkdf2_sha256$0$00$00")


def test_purge_expired_tokens_keeps_live_ones(db, monkeypatch):
    """Purging removes expired tokens and keeps live ones."""
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow
    from app.security import purge_expired_tokens

    user = User(username="p", password_hash="x", name="P", role=Role.admin,
                organisation=Organisation(name="Org"))
    db.add(user)
    db.flush()
    live, stale = create_token(db, user), create_token(db, user)
    db.flush()
    db.get(AuthToken, token_digest(stale)).created_at = (
        utcnow() - timedelta(hours=settings.TOKEN_TTL_HOURS + 1))
    db.flush()

    assert purge_expired_tokens(db) == 1
    assert db.get(AuthToken, token_digest(live)) is not None

    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 0)
    assert purge_expired_tokens(db) == 0


def test_token_digest_is_sha256_hex():
    """Tokens are stored as their 64-character SHA-256 digest."""
    d = token_digest("abc")
    assert len(d) == 64 and d == token_digest("abc") and d != token_digest("abd")


def test_session_expires_after_the_ttl(monkeypatch):
    """A sign-in session older than TOKEN_TTL_HOURS is expired."""
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow
    from app.security import token_expired
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 12)
    fresh = AuthToken(token="a", user_id="u", created_at=utcnow() - timedelta(hours=11))
    old = AuthToken(token="b", user_id="u", created_at=utcnow() - timedelta(hours=13))
    assert not token_expired(fresh) and token_expired(old)


def test_sessions_never_expire_without_a_ttl(monkeypatch):
    """With TOKEN_TTL_HOURS at 0 sessions do not expire."""
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow
    from app.security import token_expired
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 0)
    row = AuthToken(token="a", user_id="u", created_at=utcnow() - timedelta(days=400))
    assert not token_expired(row)


def test_personal_token_follows_its_own_expiry(monkeypatch):
    """A named API token expires on its own date, whatever the session TTL."""
    from datetime import timedelta

    from app.config import settings
    from app.models import AuthToken, utcnow
    from app.security import token_expired
    monkeypatch.setattr(settings, "TOKEN_TTL_HOURS", 1)
    old = utcnow() - timedelta(days=30)
    live = AuthToken(token="a", user_id="u", name="x", created_at=old,
                     expires_at=utcnow() + timedelta(days=1))
    dead = AuthToken(token="b", user_id="u", name="y", created_at=old,
                     expires_at=utcnow() - timedelta(minutes=1))
    forever = AuthToken(token="c", user_id="u", name="z", created_at=old, expires_at=None)
    assert not token_expired(live) and token_expired(dead) and not token_expired(forever)


def test_requests_need_the_bearer_prefix(client, admin_token):
    """A token without "Bearer " in front is refused."""
    assert client.get("/api/v1/auth/me",
                      headers={"Authorization": admin_token}).status_code == 401


def test_deactivated_user_token_stops_working(client, admin_token, school_op_token, seeded_db):
    """Once an account is deactivated its existing token is refused."""
    from tests.conftest import auth, get_user
    get_user(seeded_db, "school_op").active = False
    seeded_db.commit()
    assert client.get("/api/v1/auth/me", headers=auth(school_op_token)).status_code == 401
