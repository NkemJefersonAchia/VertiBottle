"""Login / identity endpoints. Any of the five seeded demo users can log in
here; the frontend also uses this as its role switcher."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..database import get_db
from ..models import AuthToken, User, ensure_utc, utcnow
from ..schemas import LoginRequest, LoginResponse, PasswordChange, ProfileUpdate, UserOut
from ..security import create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _locked(user: User) -> bool:
    until = ensure_utc(user.locked_until)
    return until is not None and until > utcnow()


def _record_failure(db: Session, user: User) -> None:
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
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdate, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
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
    token = request.headers["Authorization"].removeprefix("Bearer ")
    db.execute(delete(AuthToken).where(AuthToken.token == token))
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
    keep = request.headers["Authorization"].removeprefix("Bearer ")
    db.execute(delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.token != keep))
    audit.log(db, user.username, "password_changed", "", organisation_id=user.organisation_id)
    db.commit()


class SessionOut(BaseModel):
    id: str  # first 8 characters of the token; the token itself is never shown
    created_at: datetime
    current: bool


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Your signed-in devices, newest first."""
    mine = request.headers["Authorization"].removeprefix("Bearer ")
    rows = db.scalars(select(AuthToken).where(AuthToken.user_id == user.id)
                      .order_by(AuthToken.created_at.desc())).all()
    return [SessionOut(id=r.token[:8], created_at=r.created_at, current=r.token == mine)
            for r in rows]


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
