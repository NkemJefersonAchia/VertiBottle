"""Login / identity endpoints. Any of the five seeded demo users can log in
here; the frontend also uses this as its role switcher."""

import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..database import get_db
from ..models import AuthToken, User, ensure_utc, utcnow
from ..schemas import LoginRequest, LoginResponse, PasswordChange, ProfileUpdate, UserOut
from ..security import (
    create_token,
    current_user,
    hash_password,
    request_token_digest,
    token_digest,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _locked(user: User) -> bool:
    """True while the account is inside a lockout window."""
    until = ensure_utc(user.locked_until)
    return until is not None and until > utcnow()


def _record_failure(db: Session, user: User) -> None:
    """Count a failed sign-in; after LOGIN_MAX_FAILURES, lock the account for
    LOGIN_LOCKOUT_MINUTES and audit it.
    """
    user.failed_logins = (user.failed_logins or 0) + 1
    if user.failed_logins >= settings.LOGIN_MAX_FAILURES:
        user.locked_until = utcnow() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        user.failed_logins = 0
        audit.log(db, "system", "login_locked",
                  f"{user.username} locked for {settings.LOGIN_LOCKOUT_MINUTES} min "
                  f"after {settings.LOGIN_MAX_FAILURES} failed logins", user.site_id,
                  organisation_id=user.organisation_id)
    db.commit()


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    """Exchange a username and password for a bearer token. Wrong password and unknown user give
    the same 401 so usernames cannot be probed.
    """
    user = db.scalar(select(User).where(User.username == body.username))
    if user is not None and _locked(user):
        # Checked before the password so a locked account cannot be used to
        # keep guessing; 429 tells the client to wait rather than retry.
        raise HTTPException(429, "Too many failed attempts. Try again later.")
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        if user is not None:
            _record_failure(db, user)
        raise HTTPException(401, "Invalid username or password")
    user.failed_logins = 0
    user.locked_until = None
    token = create_token(db, user)
    audit.log(db, user.username, "login", f"{user.role.value} logged in",
              organisation_id=user.organisation_id)
    db.commit()
    return LoginResponse(token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    """The signed-in account."""
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdate, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    """Change your own name, contact details, language or quiet hours. Role and site stay with
    the admin.
    """
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        audit.log(db, user.username, "profile_updated", ", ".join(sorted(changes)),
                  organisation_id=user.organisation_id)
    db.commit()
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    """Revoke the token used for this request. Other sessions the same user
    has open (another tablet, the phone) stay signed in."""
    db.execute(delete(AuthToken).where(AuthToken.token == request_token_digest(request)))
    audit.log(db, user.username, "logout", f"{user.role.value} logged out",
              organisation_id=user.organisation_id)
    db.commit()


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Change your own password. Every other session is signed out; the
    one making the change stays signed in."""
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(400, "New password must be different")
    user.password_hash = hash_password(body.new_password)
    keep = request_token_digest(request)
    db.execute(delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.token != keep))
    audit.log(db, user.username, "password_changed", "", organisation_id=user.organisation_id)
    db.commit()


class SessionOut(BaseModel):
    """A signed-in session or API token, shown by its first characters only."""
    id: str  # first 8 characters of the token; the token itself is never shown
    created_at: datetime
    current: bool
    name: str | None = None  # set for personal API tokens
    expires_at: datetime | None = None


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Your signed-in devices, newest first."""
    mine = request_token_digest(request)
    rows = db.scalars(select(AuthToken).where(AuthToken.user_id == user.id)
                      .order_by(AuthToken.created_at.desc())).all()
    return [SessionOut(id=r.token[:8], created_at=r.created_at, current=r.token == mine,
                       name=r.name, expires_at=r.expires_at) for r in rows]


class ApiTokenIn(BaseModel):
    """A named API token and how many days it lasts."""
    name: str = Field(min_length=1, max_length=64)
    days: int | None = Field(90, ge=1, le=3650)  # None = never expires


@router.post("/tokens", status_code=201)
def create_api_token(body: ApiTokenIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """A named, long-lived token for scripts and integrations, with the
    same permissions as you. Shown once; revoke it from your sessions."""
    raw = "vbt_" + secrets.token_hex(28)
    expires = utcnow() + timedelta(days=body.days) if body.days else None
    db.add(AuthToken(token=token_digest(raw), user_id=user.id, name=body.name,
                     expires_at=expires))
    audit.log(db, user.username, "api_token_created", body.name,
              organisation_id=user.organisation_id)
    db.commit()
    return {"token": raw, "name": body.name, "expires_at": expires}


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(session_id: str, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Sign out one of your devices (e.g. a lost phone)."""
    rows = [r for r in db.scalars(select(AuthToken).where(AuthToken.user_id == user.id))
            if r.token.startswith(session_id)]
    if len(session_id) < 8 or len(rows) != 1:
        raise HTTPException(404, "Session not found")
    db.delete(rows[0])
    audit.log(db, user.username, "session_revoked", session_id,
              organisation_id=user.organisation_id)
    db.commit()
