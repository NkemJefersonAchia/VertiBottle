"""Hourly and daily aggregates of the readings table.

Hourly buckets are computed from raw readings; daily buckets from the
hourly ones (count-weighted), so a day can still be rolled up after its raw
readings have been pruned. Only closed buckets are rolled up, oldest first,
and each call does a bounded amount of work so the maintenance loop never
stalls catching up on a large backlog.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Row, delete, func, select
from sqlalchemy.orm import Session

from .models import Reading, ReadingRollup, utcnow

PERIODS: dict[str, timedelta] = {"hour": timedelta(hours=1), "day": timedelta(days=1)}

# Upper bound on buckets processed per period per call.
MAX_BUCKETS_PER_RUN = 168


def _aware(ts: datetime | None) -> datetime | None:
    """Treat a naive timestamp (from SQLite) as UTC."""
    return ts.replace(tzinfo=UTC) if ts is not None and ts.tzinfo is None else ts


def floor(ts: datetime, period: str) -> datetime:
    """Start of the hour or UTC day that contains ts."""
    ts = _aware(ts).astimezone(UTC)
    if period == "hour":
        return ts.replace(minute=0, second=0, microsecond=0)
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def _hour_rows(db: Session, start: datetime, end: datetime) -> list[Row]:
    """Count, min, max and mean per site and parameter for raw readings in [start, end)."""
    return db.execute(
        select(Reading.site_id, Reading.parameter, func.count(), func.min(Reading.value),
               func.max(Reading.value), func.avg(Reading.value))
        .where(Reading.ts >= start, Reading.ts < end)
        .group_by(Reading.site_id, Reading.parameter)
    ).all()


def _day_rows(db: Session, start: datetime, end: datetime) -> list[Row]:
    """Daily figures built from the hourly rollups, with the mean weighted by each hour's count."""
    h = ReadingRollup
    total = func.sum(h.count)
    return db.execute(
        select(h.site_id, h.parameter, total, func.min(h.min), func.max(h.max),
               func.sum(h.mean * h.count) / total)
        .where(h.period == "hour", h.bucket >= start, h.bucket < end)
        .group_by(h.site_id, h.parameter)
    ).all()


def _next_source(db: Session, period: str, after: datetime | None) -> datetime | None:
    """Start of the first bucket at or after `after` that has source data.
    Empty buckets produce no rollup rows, so the stored rollups can't serve
    as a watermark across a gap (a node offline for a day); jumping straight
    to the next data keeps every run moving forward."""
    if period == "hour":
        q = select(func.min(Reading.ts))
        if after is not None:
            q = q.where(Reading.ts >= after)
    else:
        q = select(func.min(ReadingRollup.bucket)).where(ReadingRollup.period == "hour")
        if after is not None:
            q = q.where(ReadingRollup.bucket >= after)
    first = _aware(db.scalar(q))
    return floor(first, period) if first is not None else None


def compute_bucket(db: Session, period: str, bucket: datetime) -> int:
    """(Re)compute one bucket for every site and parameter. Returns rows written."""
    end = bucket + PERIODS[period]
    db.execute(delete(ReadingRollup).where(ReadingRollup.period == period,
                                           ReadingRollup.bucket == bucket))
    rows = (_hour_rows if period == "hour" else _day_rows)(db, bucket, end)
    for site_id, parameter, count, lo, hi, mean in rows:
        db.add(ReadingRollup(site_id=site_id, parameter=parameter, period=period,
                             bucket=bucket, count=count, min=lo, max=hi, mean=mean))
    db.flush()
    return len(rows)


def roll_up(db: Session, period: str, now: datetime | None = None) -> int:
    """Compute closed buckets after the newest one already stored.
    Returns the number of buckets processed. Caller commits."""
    step = PERIODS[period]
    newest = _aware(db.scalar(select(func.max(ReadingRollup.bucket))
                              .where(ReadingRollup.period == period)))
    closed_until = floor(now or utcnow(), period)  # the current bucket is still open
    done = 0
    bucket = _next_source(db, period, newest + step if newest else None)
    while bucket is not None and bucket < closed_until and done < MAX_BUCKETS_PER_RUN:
        compute_bucket(db, period, bucket)
        done += 1
        bucket = _next_source(db, period, bucket + step)
    return done


def roll_up_all(db: Session, now: datetime | None = None) -> None:
    """Bring hourly then daily rollups up to date. Hourly first, since days are built from hours."""
    roll_up(db, "hour", now)
    roll_up(db, "day", now)
