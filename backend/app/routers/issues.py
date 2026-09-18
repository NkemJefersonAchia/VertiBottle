"""Plant issue log: pests, disease and deficiencies seen on the round."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import PlantIssue, User
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/issues", tags=["issues"])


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


@router.get("", response_model=list[IssueOut])
def list_issues(site_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """The site's plant issues, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(PlantIssue).where(PlantIssue.site_id == site_id)
                      .order_by(PlantIssue.found_at.desc())).all()
