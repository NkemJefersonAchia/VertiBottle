"""Monthly site report: conditions, alerts, harvests and money for a month."""

import csv
import io
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import season
from ..database import get_db
from ..models import Alert, Cost, Harvest, Lesson, Parameter, Reading, Sale, Site, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/report", tags=["reports"])


def _month_bounds(month: str) -> tuple[datetime, datetime]:
    """Start and end (exclusive) of a YYYY-MM month in UTC; 422 for anything else."""
    try:
        start = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC)
    except ValueError:
        raise HTTPException(422, "month must look like 2026-08") from None
    end = start.replace(year=start.year + 1, month=1) if start.month == 12 \
        else start.replace(month=start.month + 1)
    return start, end


def build_report(db: Session, site: Site, month: str) -> dict:
    """One month at one site: reading statistics against the target bands, alerts raised, kg
    harvested, money in and out, and lessons held with the number of learners.
    """
    start, end = _month_bounds(month)
    stats = {p: s for p, *s in db.execute(
        select(Reading.parameter, func.count(), func.min(Reading.value),
               func.max(Reading.value), func.avg(Reading.value))
        .where(Reading.site_id == site.id, Reading.ts >= start, Reading.ts < end)
        .group_by(Reading.parameter))}
    conditions = []
    for p in Parameter:
        count, lo, hi, mean = stats.get(p, (0, None, None, None))
        band_min, band_max = site.band(p)
        conditions.append({"parameter": p.value, "readings": count, "min": lo, "max": hi,
                           "mean": round(mean, 2) if mean is not None else None,
                           "band_min": band_min, "band_max": band_max})

    def total(col, model, ts_col):
        """Sum of a column for this site within the month, 0 when empty."""
        return db.scalar(select(func.coalesce(func.sum(col), 0)).where(
            model.site_id == site.id, ts_col >= start, ts_col < end))

    alerts = db.scalar(select(func.count(Alert.id)).where(
        Alert.site_id == site.id, Alert.raised_at.is_not(None),
        Alert.created_at >= start, Alert.created_at < end))
    lessons, learners = db.execute(
        select(func.count(Lesson.id), func.coalesce(func.sum(Lesson.learners), 0)).where(
            Lesson.site_id == site.id, Lesson.held_on >= start.date(),
            Lesson.held_on < end.date())).one()
    revenue = int(total(Sale.amount, Sale, Sale.sold_on))
    costs = int(total(Cost.amount, Cost, Cost.spent_on))
    return {
        "site": site.name, "month": month, "conditions": conditions, "alerts": alerts,
        "harvested_kg": round(total(Harvest.quantity_kg, Harvest, Harvest.harvested_on), 2),
        "revenue": revenue, "costs": costs, "profit": revenue - costs,
        "lessons": lessons, "learners": int(learners),
    }


@router.get("")
def report(site_id: str, month: str = Query(..., description="YYYY-MM"),
           db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The monthly site report as JSON."""
    return build_report(db, get_site_or_404(db, site_id, user), month)


class CropSeasonOut(BaseModel):
    """How one crop did over the period. Rates are null when there is nothing to divide by."""
    model_config = ConfigDict(from_attributes=True)
    crop_name: str
    seeds: int
    germination_percent: float | None
    plants: int
    plants_lost: int
    survival_percent: float | None
    harvested_kg: float
    waste_kg: float
    waste_percent: float | None
    grams_per_plant: float | None
    sold_kg: float
    revenue: int
    price_per_kg: float | None


@router.get("/crops", response_model=list[CropSeasonOut])
def crop_report(site_id: str, days: int = Query(180, ge=7, le=3660),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Each crop's seeds, germination, plants, survival, harvest and sales over `days` days."""
    site = get_site_or_404(db, site_id, user)
    return season.crop_seasons(db, site, utcnow() - timedelta(days=days))


@router.get(".csv")
def report_csv(site_id: str, month: str = Query(...), db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """The monthly site report as a CSV download: totals first, then one row per parameter."""
    site = get_site_or_404(db, site_id, user)
    r = build_report(db, site, month)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["site", r["site"]])
    w.writerow(["month", r["month"]])
    for key in ("alerts", "harvested_kg", "revenue", "costs", "profit", "lessons", "learners"):
        w.writerow([key, r[key]])
    w.writerow([])
    w.writerow(["parameter", "readings", "min", "max", "mean", "band_min", "band_max"])
    for c in r["conditions"]:
        w.writerow([c[k] for k in ("parameter", "readings", "min", "max", "mean",
                                   "band_min", "band_max")])
    name = f'{site.name.replace(" ", "_")}_{month}_report.csv'
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


org_router = APIRouter(prefix="/api/v1/report", tags=["reports"])


@org_router.get("")
def organisation_report(month: str = Query(..., description="YYYY-MM"),
                        db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The month for every active site in the organisation, plus totals."""
    _month_bounds(month)
    sites = db.scalars(select(Site).where(Site.organisation_id == user.organisation_id,
                                          Site.active.is_(True)).order_by(Site.name)).all()
    rows = [build_report(db, s, month) for s in sites]
    totals = {k: sum(r[k] for r in rows)
              for k in ("alerts", "harvested_kg", "revenue", "costs", "profit", "lessons",
                        "learners")}
    totals["harvested_kg"] = round(totals["harvested_kg"], 2)
    return {"month": month, "totals": totals, "sites": [
        {k: r[k] for k in ("site", "alerts", "harvested_kg", "revenue", "costs", "profit",
                           "lessons", "learners")}
        for r in rows]}
