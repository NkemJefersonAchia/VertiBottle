"""Reading queries for the dashboard charts (FR 3.1) and CSV export for
agronomists (use case: Export Data)."""

import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Parameter, Reading, ReadingRollup, Role, User, utcnow
from ..schemas import ParameterSeries, ParameterSummary, ReadingPoint, RollupPoint, RollupSeries
from ..security import current_user, require_roles
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/readings", tags=["readings"])

# Upper bounds on the look-back windows. Without them a single request for
# hours=10**9 scans the whole table; with them a bad client gets a 422.
MAX_SERIES_HOURS = 24 * 7
MAX_EXPORT_DAYS = 366


@router.get("", response_model=list[ParameterSeries])
def series(site_id: str,
           hours: int = Query(24, ge=1, le=MAX_SERIES_HOURS,
                              description="Look-back window in hours"),
           db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Time series per parameter for one site — the endpoint the dashboard
    polls every ~30 s (SRS 2.1 step 10). Returns every parameter with its
    target band so the frontend can shade the healthy zone."""
    site = get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(hours=hours)

    rows = db.scalars(
        select(Reading)
        .where(Reading.site_id == site_id, Reading.ts >= since)
        .order_by(Reading.ts)
    ).all()

    by_param: dict[Parameter, list[Reading]] = {p: [] for p in Parameter}
    for r in rows:
        by_param[r.parameter].append(r)

    out: list[ParameterSeries] = []
    for param in Parameter:
        band_min, band_max = site.band(param)
        points = by_param[param]
        latest = points[-1] if points else None
        out.append(ParameterSeries(
            parameter=param,
            band_min=band_min,
            band_max=band_max,
            latest=latest.value if latest else None,
            latest_ts=latest.ts if latest else None,
            in_band=(band_min <= latest.value <= band_max) if latest else None,
            points=[ReadingPoint(ts=r.ts, value=r.value) for r in points],
        ))
    return out


@router.get("/rollups", response_model=list[RollupSeries])
def rollup_series(site_id: str,
                  period: str = Query("hour", pattern="^(hour|day)$"),
                  days: int = Query(30, ge=1, le=MAX_EXPORT_DAYS),
                  db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Hourly or daily min/max/mean per parameter, for long-range charts."""
    get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(days=days)
    rows = db.scalars(
        select(ReadingRollup)
        .where(ReadingRollup.site_id == site_id, ReadingRollup.period == period,
               ReadingRollup.bucket >= since)
        .order_by(ReadingRollup.bucket)
    ).all()
    out = {p: RollupSeries(parameter=p, period=period, points=[]) for p in Parameter}
    for r in rows:
        out[r.parameter].points.append(RollupPoint.model_validate(r))
    return list(out.values())


@router.get("/summary", response_model=list[ParameterSummary])
def summary(site_id: str, hours: int = Query(24, ge=1, le=MAX_SERIES_HOURS),
            db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Min/max/mean per parameter over the window, next to the target band."""
    site = get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(hours=hours)
    stats = {row[0]: row[1:] for row in db.execute(
        select(Reading.parameter, func.count(), func.min(Reading.value),
               func.max(Reading.value), func.avg(Reading.value))
        .where(Reading.site_id == site_id, Reading.ts >= since)
        .group_by(Reading.parameter))}
    out = []
    for p in Parameter:
        count, lo, hi, mean = stats.get(p, (0, None, None, None))
        band_min, band_max = site.band(p)
        out.append(ParameterSummary(parameter=p, count=count, min=lo, max=hi, mean=mean,
                                    band_min=band_min, band_max=band_max))
    return out


@router.get("/export.csv")
def export_csv(site_id: str,
               days: int = Query(30, ge=1, le=MAX_EXPORT_DAYS,
                                 description="Look-back window in days"),
               db: Session = Depends(get_db),
               user: User = Depends(require_roles(
                   Role.agronomist, Role.coordinator, Role.admin))):
    """CSV export of raw readings (agronomist/researcher use case). Limited
    to the staff roles; operators work from the charts."""
    site = get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(days=days)
    rows = db.scalars(
        select(Reading)
        .where(Reading.site_id == site_id, Reading.ts >= since)
        .order_by(Reading.ts)
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp_utc", "site", "parameter", "value"])
    for r in rows:
        writer.writerow([r.ts.isoformat(), site.name, r.parameter.value, r.value])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition":
                 f'attachment; filename="{site.name.replace(" ", "_")}_readings.csv"'},
    )
