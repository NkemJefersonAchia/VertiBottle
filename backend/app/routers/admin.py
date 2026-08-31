"""Administration endpoints (FR 7.2, FR 8): operator management, audit log
viewing, node health. Audit log is read-only by design — there is no write
endpoint (the backend appends internally) and no update/delete anywhere."""

import csv
import io
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from .. import audit
from ..config import settings
from ..database import get_db
from ..models import AuditLog, AuthToken, Role, SensorNode, Site, User, Webhook, ensure_utc, utcnow
from ..pagination import Page, paginate
from ..schemas import AuditEntry, NodeHealth, OperatorCreate, OperatorUpdate, UserOut
from ..security import ADMIN_ONLY, current_user, hash_password, require_roles
from ..tenancy import org_site_ids

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(action: str | None = None, site_id: str | None = None,
              page: Page = Depends(paginate(200)),
              db: Session = Depends(get_db),
              user: User = Depends(require_roles(Role.admin, Role.coordinator))):
    """Append-only audit trail (FR 8.1). Filterable by action type so the
    demo can show e.g. only threshold changes or only acknowledgements."""
    q = page.apply(select(AuditLog)
                   .where(AuditLog.organisation_id == user.organisation_id)
                   .order_by(AuditLog.ts.desc(), AuditLog.id.desc()))
    if action:
        q = q.where(AuditLog.action == action)
    if site_id:
        q = q.where(AuditLog.site_id == site_id)
    return db.scalars(q).all()


@router.get("/audit.csv")
def audit_csv(days: int = 30, action: str | None = None, db: Session = Depends(get_db),
              user: User = Depends(require_roles(Role.admin, Role.coordinator))):
    """The audit trail as CSV for the last `days` days (at most 365), for
    funders and inspections. Per-reading entries are left out."""
    since = utcnow() - timedelta(days=max(1, min(days, 365)))
    q = (select(AuditLog).where(AuditLog.organisation_id == user.organisation_id,
                                AuditLog.ts >= since, AuditLog.action != "reading")
         .order_by(AuditLog.ts))
    if action:
        q = q.where(AuditLog.action == action)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "actor", "action", "detail", "site_id"])
    for row in db.scalars(q):
        w.writerow([row.ts.isoformat(), row.actor, row.action, row.detail, row.site_id or ""])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="vertibottle_audit.csv"'})


@router.get("/health", response_model=list[NodeHealth])
def node_health(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """FR 8.2: which nodes are up and when they last reported. Any logged-in
    role may check this — reliability is everyone's problem (SRS 5.5)."""
    nodes = db.scalars(select(SensorNode)
                       .where(SensorNode.site_id.in_(org_site_ids(user)))
                       .options(selectinload(SensorNode.site))).all()
    out = []
    for n in nodes:
        last_seen = ensure_utc(n.last_seen)
        online = bool(
            last_seen
            and (utcnow() - last_seen) < timedelta(seconds=settings.NODE_OFFLINE_AFTER_SECONDS)
        )
        out.append(NodeHealth(
            site_id=n.site_id, site_name=n.site.name, node_id=n.id, label=n.label,
            connectivity=n.connectivity, last_seen=n.last_seen, online=online,
            battery_pct=n.battery_pct, rssi_dbm=n.rssi_dbm, firmware=n.firmware,
        ))
    return out


def _site_in_org(db: Session, site_id: str, user: User) -> bool:
    """True if the site exists and belongs to the caller's organisation."""
    site = db.get(Site, site_id)
    return site is not None and site.organisation_id == user.organisation_id


def _user_in_org_or_404(db: Session, user_id: str, user: User) -> User:
    """A user in the caller's organisation, or 404. Other organisations' users look missing."""
    target = db.get(User, user_id)
    if target is None or target.organisation_id != user.organisation_id:
        raise HTTPException(404, "User not found")
    return target


def _phone_taken(db: Session, phone: str | None, exclude_id: str | None = None) -> bool:
    """A phone number is the caller's identity on USSD (and the SMS
    recipient), so two active accounts may never share one, across all
    organisations: the gateway only tells us the number."""
    if not phone:
        return False
    q = select(User.id).where(User.phone == phone, User.active.is_(True))
    if exclude_id:
        q = q.where(User.id != exclude_id)
    return db.scalar(q.limit(1)) is not None


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Every account in the organisation, by username."""
    return db.scalars(select(User).where(User.organisation_id == user.organisation_id)
                      .order_by(User.username)).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: OperatorCreate, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Create an account. Usernames are unique across the system; a phone number may belong to
    only one active account so USSD sign-in is unambiguous.
    """
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, "Username already exists")
    if body.site_id is not None and not _site_in_org(db, body.site_id, user):
        raise HTTPException(400, "Unknown site_id")
    if _phone_taken(db, body.phone):
        raise HTTPException(409, "Phone number already belongs to another account")
    new = User(
        username=body.username,
        password_hash=hash_password(body.password),
        name=body.name,
        role=body.role,
        site_id=body.site_id,
        phone=body.phone,
        email=body.email,
        language=body.language,
        preferred_channel=body.preferred_channel,
        organisation_id=user.organisation_id,
    )
    db.add(new)
    audit.log(db, user.username, "operator_created",
              f"{body.username} ({body.role.value}) site={body.site_id}", body.site_id,
              organisation_id=user.organisation_id)
    db.commit()
    return new


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: str, body: OperatorUpdate,
                db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Change an account's details, site, role or active flag. The phone-number rule is checked
    against the account as it will be after the change.
    """
    target = _user_in_org_or_404(db, user_id, user)
    changes = body.model_dump(exclude_none=True)
    if "site_id" in changes and not _site_in_org(db, changes["site_id"], user):
        raise HTTPException(400, "Unknown site_id")
    phone_after = changes.get("phone", target.phone)
    active_after = changes.get("active", target.active)
    if active_after and _phone_taken(db, phone_after, exclude_id=target.id):
        raise HTTPException(409, "Phone number already belongs to another account")
    for field, value in changes.items():
        setattr(target, field, value)
    audit.log(db, user.username, "operator_updated",
              f"{target.username}: {changes}", target.site_id,
              organisation_id=user.organisation_id)
    db.commit()
    return target


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: str, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Set a temporary password for someone who forgot theirs and sign out
    all their sessions. The temporary password is returned once."""
    target = _user_in_org_or_404(db, user_id, user)
    temporary = secrets.token_urlsafe(9)
    target.password_hash = hash_password(temporary)
    target.failed_logins, target.locked_until = 0, None
    db.execute(delete(AuthToken).where(AuthToken.user_id == target.id))
    audit.log(db, user.username, "password_reset", target.username, target.site_id,
              organisation_id=user.organisation_id)
    db.commit()
    return {"temporary_password": temporary}


@router.post("/users/{user_id}/unlock", response_model=UserOut)
def unlock_user(user_id: str, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Clear a login lockout early, e.g. when a teacher fat-fingered their
    password before a lesson and cannot wait out the lock."""
    target = _user_in_org_or_404(db, user_id, user)
    target.failed_logins = 0
    target.locked_until = None
    audit.log(db, user.username, "user_unlocked", target.username, target.site_id,
              organisation_id=user.organisation_id)
    db.commit()
    return target


class WebhookIn(BaseModel):
    """An HTTPS address to send events to."""
    url: str = Field(pattern=r"^https://", max_length=500)


class WebhookOut(BaseModel):
    """A registered webhook and how its last delivery went."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    url: str
    active: bool
    last_status: int | None


@router.get("/webhooks", response_model=list[WebhookOut])
def list_webhooks(db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """The organisation's webhook endpoints, oldest first, with the last delivery status. Secrets
    are never shown again.
    """
    return db.scalars(select(Webhook).where(Webhook.organisation_id == user.organisation_id)
                      .order_by(Webhook.created_at)).all()


@router.post("/webhooks", status_code=201)
def add_webhook(body: WebhookIn, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Register an HTTPS endpoint for alert events. The signing secret is
    returned once."""
    hook = Webhook(organisation_id=user.organisation_id, url=body.url,
                   secret=secrets.token_hex(32))
    db.add(hook)
    audit.log(db, user.username, "webhook_added", body.url,
              organisation_id=user.organisation_id)
    db.commit()
    return {"id": hook.id, "url": hook.url, "secret": hook.secret}


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: str, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Stop sending events to this endpoint."""
    hook = db.get(Webhook, webhook_id)
    if hook is None or hook.organisation_id != user.organisation_id:
        raise HTTPException(404, "Webhook not found")
    db.delete(hook)
    db.commit()
