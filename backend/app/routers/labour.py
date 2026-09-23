"""Work log: who worked at a site, on what, and for how long."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, WorkEntry, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/work", tags=["work"])


class WorkIn(BaseModel):
    """Hours one person worked on one day."""
    worker: str = Field(min_length=1, max_length=120)
    job: Literal["planting", "harvest", "upkeep", "selling", "other"]
    hours: float = Field(gt=0, le=24)
    worked_on: date | None = None


class WorkOut(WorkIn):
    """A recorded work entry."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    worked_on: date


@router.post("", response_model=WorkOut, status_code=201)
def log_work(site_id: str, body: WorkIn, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    """Log hours worked; the day defaults to today."""
    site = get_site_or_404(db, site_id, user)
    entry = WorkEntry(site_id=site.id, recorded_by=user.id,
                      **body.model_dump(exclude={"worked_on"}),
                      worked_on=body.worked_on or utcnow().date())
    db.add(entry)
    db.commit()
    return entry
