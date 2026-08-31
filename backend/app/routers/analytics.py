"""Alert analytics: how fast problems are noticed and fixed, per site."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Alert, Parameter, Reading, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404, org_site_ids
from ..trends import hours_to_edge, slope_per_hour

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class SiteAlertStats(BaseModel):
    """A site's alert count and response times."""
    site_id: str
    site_name: str
    alerts: int
    acknowledged: int
    mtta_minutes: float | None  # mean time to acknowledge
    mttr_minutes: float | None  # mean time to resolve


def _minutes(pairs: list[tuple[datetime | None, datetime | None]]) -> float | None:
    """Mean gap in minutes across (start, end) pairs, skipping incomplete pairs; None if there
    are none.
    """
    deltas = [(b - a).total_seconds() / 60 for a, b in pairs if a and b]
    return round(sum(deltas) / len(deltas), 1) if deltas else None


@router.get("/alerts", response_model=list[SiteAlertStats])
def alert_stats(days: int = Query(30, ge=1, le=366), db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Per site over the last `days` days: alerts raised, mean time to acknowledge (MTTA) and
    mean time to resolve (MTTR).
    """
    since = utcnow() - timedelta(days=days)
    alerts = db.scalars(select(Alert).where(Alert.site_id.in_(org_site_ids(user)),
                                            Alert.raised_at.is_not(None),
                                            Alert.created_at >= since)).all()
    by_site: dict[str, list[Alert]] = {}
    for a in alerts:
        by_site.setdefault(a.site_id, []).append(a)
    out = []
    for site_id, rows in by_site.items():
        out.append(SiteAlertStats(
            site_id=site_id, site_name=rows[0].site.name, alerts=len(rows),
            acknowledged=sum(1 for a in rows if a.acknowledged_at),
            mtta_minutes=_minutes((a.notified_at or a.raised_at, a.acknowledged_at) for a in rows),
            mttr_minutes=_minutes((a.raised_at, a.resolved_at) for a in rows),
        ))
    return sorted(out, key=lambda s: -s.alerts)


class Trend(BaseModel):
    """Which way a parameter is heading and how soon it may leave its band."""
    parameter: Parameter
    latest: float | None
    slope_per_hour: float | None
    hours_to_edge: float | None
    warning: bool


TREND_WINDOW_HOURS = 6
TREND_HORIZON_HOURS = 12
MIN_TREND_SPAN_HOURS = 1.0


@router.get("/trends", response_model=list[Trend])
def trends(site_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Per-parameter drift over the last few hours; `warning` when the band
    edge would be crossed within TREND_HORIZON_HOURS at the current rate."""
    site = get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(hours=TREND_WINDOW_HOURS)
    rows = db.execute(select(Reading.parameter, Reading.ts, Reading.value)
                      .where(Reading.site_id == site_id, Reading.ts >= since)
                      .order_by(Reading.ts)).all()
    series: dict[Parameter, list] = {p: [] for p in Parameter}
    for p, ts, v in rows:
        series[p].append((ts, v))
    out = []
    for p, pts in series.items():
        # Extrapolating minutes of sensor noise gives nonsense, and light
        # follows the sun rather than drifting; neither gets a trend.
        span_h = (pts[-1][0] - pts[0][0]).total_seconds() / 3600 if pts else 0
        slope = slope_per_hour(pts) if span_h >= MIN_TREND_SPAN_HOURS and p is not Parameter.light \
            else None
        latest = pts[-1][1] if pts else None
        eta = hours_to_edge(latest, slope, *site.band(p)) if slope and latest is not None else None
        out.append(Trend(parameter=p, latest=latest, slope_per_hour=slope,
                         hours_to_edge=round(eta, 1) if eta is not None else None,
                         warning=eta is not None and eta <= TREND_HORIZON_HOURS))
    return out
