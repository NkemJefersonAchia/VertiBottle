"""Work log: who worked at a site, on what, and for how long."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Cost, Harvest, User, WorkEntry, utcnow
from ..pagination import Page, paginate
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/work", tags=["work"])


class WorkIn(BaseModel):
    """Hours one person worked on one day."""
    worker: str = Field(min_length=1, max_length=120)
    job: Literal["planting", "harvest", "upkeep", "selling", "other"]
    hours: float = Field(gt=0, le=24)
    worked_on: date | None = None
    pay: int | None = Field(None, ge=0, le=10**9)  # XAF

    @field_validator("worked_on")
    @classmethod
    def _not_in_the_future(cls, value: date | None) -> date | None:
        """One day is allowed, for phones ahead of UTC."""
        if value is not None and value > utcnow().date() + timedelta(days=1):
            raise ValueError("worked_on is in the future")
        return value


class WorkOut(BaseModel):
    """A recorded work entry."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    worker: str
    job: str
    hours: float
    worked_on: date


@router.get("", response_model=list[WorkOut])
def list_work(site_id: str, page: Page = Depends(paginate(100)), db: Session = Depends(get_db),
              user: User = Depends(current_user)):
    """Work at the site, most recent day first."""
    get_site_or_404(db, site_id, user)
    q = select(WorkEntry).where(WorkEntry.site_id == site_id)
    return db.scalars(page.apply(q.order_by(WorkEntry.worked_on.desc(), WorkEntry.id))).all()


@router.post("", response_model=WorkOut, status_code=201)
def log_work(site_id: str, body: WorkIn, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    """Log hours worked; the day defaults to today.

    Pay is also logged under the site's labour costs, so do not enter it twice.
    """
    site = get_site_or_404(db, site_id, user)
    entry = WorkEntry(site_id=site.id, recorded_by=user.id,
                      **body.model_dump(exclude={"worked_on", "pay"}),
                      worked_on=body.worked_on or utcnow().date())
    db.add(entry)
    audit.log(db, user.username, "work_logged",
              f"{site.name}: {body.worker}, {body.hours:g} h {body.job}", site.id)
    if body.pay:
        db.add(Cost(site_id=site.id, category="labour", amount=body.pay, recorded_by=user.id,
                    note=f"{body.worker}: {body.hours:g} h {body.job}",
                    spent_on=datetime.combine(entry.worked_on, time(12), UTC)))
    db.commit()
    return entry


class WorkSummary(BaseModel):
    """Hours over a period. `hours_per_kg` is null when nothing was harvested."""
    days: int
    hours: float
    by_job: dict[str, float]
    by_worker: dict[str, float]
    hours_per_kg: float | None


@router.get("/summary", response_model=WorkSummary)
def work_summary(site_id: str, days: int = Query(30, ge=1, le=3660),
                 db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Hours worked over the last `days` days, by job and by worker, and per kg harvested."""
    get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(days=days)
    entries = db.scalars(select(WorkEntry).where(WorkEntry.site_id == site_id,
                                                 WorkEntry.worked_on > since.date())).all()
    by_job: dict[str, float] = {}
    by_worker: dict[str, float] = {}
    for e in entries:
        by_job[e.job] = by_job.get(e.job, 0) + e.hours
        by_worker[e.worker] = by_worker.get(e.worker, 0) + e.hours
    hours = sum(by_job.values())
    kg = db.scalar(select(func.sum(Harvest.quantity_kg)).where(
        Harvest.site_id == site_id, Harvest.harvested_on >= since)) or 0
    return WorkSummary(days=days, hours=hours, by_job=by_job, by_worker=by_worker,
                       hours_per_kg=round(hours / kg, 2) if kg and hours else None)


@router.delete("/{entry_id}", status_code=204)
def delete_work(site_id: str, entry_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Remove an entry logged by mistake. Any pay stays in the costs: remove it there."""
    get_site_or_404(db, site_id, user)
    entry = db.get(WorkEntry, entry_id)
    if entry is None or entry.site_id != site_id:
        raise HTTPException(404, "Entry not found")
    audit.log(db, user.username, "work_deleted",
              f"{entry.worker}, {entry.hours:g} h {entry.job}", site_id)
    db.delete(entry)
    db.commit()
