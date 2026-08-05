"""Alert analytics: how fast problems are noticed and fixed, per site."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Alert, User, utcnow
from ..security import current_user
from ..tenancy import org_site_ids

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class SiteAlertStats(BaseModel):
    site_id: str
    site_name: str
    alerts: int
    acknowledged: int
    mtta_minutes: float | None  # mean time to acknowledge
    mttr_minutes: float | None  # mean time to resolve


def _minutes(pairs):
    deltas = [(b - a).total_seconds() / 60 for a, b in pairs if a and b]
    return round(sum(deltas) / len(deltas), 1) if deltas else None


@router.get("/alerts", response_model=list[SiteAlertStats])
def alert_stats(days: int = Query(30, ge=1, le=366), db: Session = Depends(get_db),
                user: User = Depends(current_user)):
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
