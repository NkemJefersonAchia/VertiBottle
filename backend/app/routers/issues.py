"""Plant issue log: pests, disease and deficiencies seen on the round."""

from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import PlantIssue, User, ensure_utc, utcnow
from ..pagination import Page, paginate
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/issues", tags=["issues"])


class IssueIn(BaseModel):
    """A problem seen on the plants."""
    kind: Literal["pest", "disease", "deficiency", "damage", "other"]
    name: str = Field(min_length=1, max_length=64)
    severity: int = Field(ge=1, le=3)  # 1 mild, 2 moderate, 3 severe
    plants_affected: int = Field(ge=1, le=100_000)
    notes: str | None = Field(None, max_length=500)
    # Sent when the entry was made offline and uploaded later.
    found_at: AwareDatetime | None = None

    @field_validator("found_at")
    @classmethod
    def _not_in_the_future(cls, value: datetime | None) -> datetime | None:
        """Allow a little clock drift on the phone, but no more."""
        if value is not None and value > utcnow() + timedelta(minutes=5):
            raise ValueError("found_at is in the future")
        return value


class IssueOut(BaseModel):
    """A recorded plant issue and what has been done about it."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    kind: str
    name: str
    severity: int
    plants_affected: int
    notes: str | None
    found_at: datetime
    reported_by: str | None
    treatment: str | None
    treated_at: datetime | None
    resolved_at: datetime | None
    withhold_days: int | None
    safe_on: date | None


@router.get("", response_model=list[IssueOut])
def list_issues(site_id: str, active: bool = False, page: Page = Depends(paginate(100)),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's plant issues, newest first. `active=true` leaves out resolved ones."""
    get_site_or_404(db, site_id, user)
    q = select(PlantIssue).where(PlantIssue.site_id == site_id)
    if active:
        q = q.where(PlantIssue.resolved_at.is_(None))
    return db.scalars(page.apply(q.order_by(PlantIssue.found_at.desc(),
                                            PlantIssue.id))).all()


@router.post("", response_model=IssueOut, status_code=201)
def report_issue(site_id: str, body: IssueIn, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Write down a problem seen on the plants."""
    site = get_site_or_404(db, site_id, user)
    issue = PlantIssue(site_id=site.id, reported_by=user.id, **body.model_dump(exclude_none=True))
    db.add(issue)
    audit.log(db, user.username, "issue_reported",
              f"{site.name}: {body.name} on {body.plants_affected} plant(s)", site.id)
    db.commit()
    return issue


class WithholdingOut(BaseModel):
    """A treatment whose produce is not safe yet."""
    issue_id: str
    name: str
    treatment: str
    treated_at: datetime
    safe_on: date


def active_withholding(db: Session, site_id: str) -> list[WithholdingOut]:
    """Treatments at the site whose waiting period has not ended, longest first. A resolved
    issue still counts: the spray stays on the leaves after the pests are gone."""
    today = utcnow().date()
    issues = db.scalars(select(PlantIssue).where(PlantIssue.site_id == site_id,
                                                 PlantIssue.withhold_days.is_not(None))).all()
    out = [WithholdingOut(issue_id=i.id, name=i.name, treatment=i.treatment,
                          treated_at=ensure_utc(i.treated_at), safe_on=i.safe_on)
           for i in issues if i.safe_on and i.safe_on > today]
    return sorted(out, key=lambda w: w.safe_on, reverse=True)


@router.get("/withholding", response_model=list[WithholdingOut])
def list_withholding(site_id: str, db: Session = Depends(get_db),
                     user: User = Depends(current_user)):
    """Treatments whose produce is not yet safe to harvest."""
    get_site_or_404(db, site_id, user)
    return active_withholding(db, site_id)


class TreatmentIn(BaseModel):
    """What was done about an issue. `withhold_days` is the wait before harvest on the label."""
    treatment: str = Field(min_length=1, max_length=200)
    withhold_days: int | None = Field(None, ge=0, le=365)


def _issue_or_404(db: Session, site_id: str, issue_id: str, user: User) -> PlantIssue:
    """An issue recorded at the site, or 404."""
    get_site_or_404(db, site_id, user)
    issue = db.get(PlantIssue, issue_id)
    if issue is None or issue.site_id != site_id:
        raise HTTPException(404, "Issue not found")
    return issue


@router.post("/{issue_id}/treat", response_model=IssueOut)
def treat_issue(site_id: str, issue_id: str, body: TreatmentIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Record a treatment. Treating again replaces the last one."""
    issue = _issue_or_404(db, site_id, issue_id, user)
    if issue.resolved_at is not None:
        raise HTTPException(409, "Issue is already resolved")
    issue.treatment, issue.treated_at = body.treatment, utcnow()
    issue.withhold_days = body.withhold_days or None
    audit.log(db, user.username, "issue_treated", f"{issue.name}: {body.treatment}", site_id)
    db.commit()
    return issue


@router.post("/{issue_id}/resolve", response_model=IssueOut)
def resolve_issue(site_id: str, issue_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """The plants have recovered, or were removed."""
    issue = _issue_or_404(db, site_id, issue_id, user)
    if issue.resolved_at is not None:
        raise HTTPException(409, "Issue is already resolved")
    issue.resolved_at = utcnow()
    audit.log(db, user.username, "issue_resolved", issue.name, site_id)
    db.commit()
    return issue


@router.post("/{issue_id}/reopen", response_model=IssueOut)
def reopen_issue(site_id: str, issue_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """The problem came back, or was resolved by mistake."""
    issue = _issue_or_404(db, site_id, issue_id, user)
    if issue.resolved_at is None:
        raise HTTPException(409, "Issue is still open")
    issue.resolved_at = None
    audit.log(db, user.username, "issue_reopened", issue.name, site_id)
    db.commit()
    return issue
