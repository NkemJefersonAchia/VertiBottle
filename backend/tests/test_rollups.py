"""Hourly/daily rollups of the readings table."""

from datetime import UTC, datetime, timedelta

import pytest

from app import rollups
from app.models import Parameter, Reading, ReadingRollup
from tests.conftest import get_site

T0 = datetime(2026, 8, 3, 0, 0, tzinfo=UTC)


@pytest.fixture()
def site(seeded_db):
    """The Maroua pilot site."""
    return get_site(seeded_db, "GSS Maroua")


def add(db, site, minutes, value, parameter=Parameter.ph):
    """Add a reading this many minutes after the start time."""
    db.add(Reading(site_id=site.id, node_id=site.sensor_node.id, parameter=parameter,
                   value=value, ts=T0 + timedelta(minutes=minutes)))


def rows(db, period):
    """Rollup rows for a period, oldest first."""
    return db.query(ReadingRollup).filter_by(period=period).order_by(ReadingRollup.bucket).all()


def test_floor():
    """Timestamps floor to the start of their hour or UTC day."""
    ts = datetime(2026, 8, 3, 14, 37, 12, tzinfo=UTC)
    assert rollups.floor(ts, "hour") == datetime(2026, 8, 3, 14, tzinfo=UTC)
    assert rollups.floor(ts, "day") == datetime(2026, 8, 3, tzinfo=UTC)
    assert rollups.floor(ts.replace(tzinfo=None), "hour").tzinfo is UTC


def test_hourly_buckets_aggregate_raw_readings(seeded_db, site):
    """Hourly buckets hold the count, min, max and mean of their readings."""
    for minutes, value in [(5, 6.0), (30, 6.4), (65, 5.0)]:
        add(seeded_db, site, minutes, value)
    seeded_db.flush()
    assert rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(hours=3)) == 2
    hours = rows(seeded_db, "hour")
    assert [(h.count, h.min, h.max) for h in hours] == [(2, 6.0, 6.4), (1, 5.0, 5.0)]
    assert hours[0].mean == pytest.approx(6.2)


def test_open_bucket_is_not_rolled_up(seeded_db, site):
    """The current hour is not rolled up until it is over."""
    add(seeded_db, site, 10, 6.0)
    seeded_db.flush()
    assert rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(minutes=50)) == 0
    assert rows(seeded_db, "hour") == []


def test_daily_buckets_weight_hours_by_count(seeded_db, site):
    # 3 readings of 6.0 in one hour, 1 reading of 5.0 in another:
    # the day mean is 5.75, not the unweighted 5.5.
    """A day's mean weights each hour by how many readings it had."""
    for m in (1, 2, 3):
        add(seeded_db, site, m, 6.0)
    add(seeded_db, site, 120, 5.0)
    seeded_db.flush()
    now = T0 + timedelta(days=1, hours=1)
    rollups.roll_up_all(seeded_db, now=now)
    (day,) = rows(seeded_db, "day")
    assert (day.count, day.min, day.max) == (4, 5.0, 6.0)
    assert day.mean == pytest.approx(5.75)


def test_roll_up_resumes_after_the_newest_bucket(seeded_db, site):
    """A later run picks up after the newest bucket instead of redoing old ones."""
    add(seeded_db, site, 5, 6.0)
    seeded_db.flush()
    rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(hours=1))
    add(seeded_db, site, 70, 6.2)
    seeded_db.flush()
    assert rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(hours=2)) == 1
    assert len(rows(seeded_db, "hour")) == 2


def test_gaps_without_data_are_skipped(seeded_db, site):
    """A node offline for a day leaves empty hours; they must neither stall
    the roll-up nor be recomputed on every run."""
    add(seeded_db, site, 0, 6.0)
    add(seeded_db, site, 30 * 60, 6.2)  # 30 hours later
    seeded_db.flush()
    now = T0 + timedelta(hours=40)
    assert rollups.roll_up(seeded_db, "hour", now=now) == 2
    assert rollups.roll_up(seeded_db, "hour", now=now) == 0


def test_backlog_is_processed_in_bounded_chunks(seeded_db, site, monkeypatch):
    """A long backlog is rolled up a bounded number of buckets per run."""
    monkeypatch.setattr(rollups, "MAX_BUCKETS_PER_RUN", 10)
    for h in range(25):
        add(seeded_db, site, h * 60 + 1, 6.0)
    seeded_db.flush()
    now = T0 + timedelta(hours=25)
    assert rollups.roll_up(seeded_db, "hour", now=now) == 10
    assert rollups.roll_up(seeded_db, "hour", now=now) == 10
    assert rollups.roll_up(seeded_db, "hour", now=now) == 5
    assert rollups.roll_up(seeded_db, "hour", now=now) == 0


def test_floor_treats_naive_times_as_utc():
    """A timestamp without a time zone (as SQLite returns) is taken as UTC."""
    naive = datetime(2026, 8, 3, 14, 37)
    assert rollups.floor(naive, "hour") == datetime(2026, 8, 3, 14, tzinfo=UTC)


def test_floor_converts_to_utc_first():
    """Days are UTC days: 00:30 at UTC+1 belongs to the previous UTC day."""
    from datetime import timezone
    ts = datetime(2026, 8, 3, 0, 30, tzinfo=timezone(timedelta(hours=1)))
    assert rollups.floor(ts, "day") == datetime(2026, 8, 2, tzinfo=UTC)


def test_roll_up_with_no_readings_does_nothing(seeded_db):
    """With no readings there is nothing to roll up."""
    assert rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(days=1)) == 0
    assert rows(seeded_db, "hour") == []


def test_roll_up_skips_empty_hours(seeded_db, site):
    """A gap with no readings produces no buckets but does not stop the run."""
    add(seeded_db, site, 5, 6.0)
    add(seeded_db, site, 5 * 60 + 5, 6.2)
    seeded_db.flush()
    assert rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(hours=6)) == 2
    assert [r.bucket.hour for r in rows(seeded_db, "hour")] == [0, 5]


def test_rollups_are_kept_per_parameter(seeded_db, site):
    """Each parameter gets its own bucket row."""
    add(seeded_db, site, 5, 6.0)
    add(seeded_db, site, 6, 900, Parameter.ec)
    seeded_db.flush()
    rollups.roll_up(seeded_db, "hour", now=T0 + timedelta(hours=1))
    assert {r.parameter for r in rows(seeded_db, "hour")} == {Parameter.ph, Parameter.ec}


def test_recomputing_a_bucket_replaces_it(seeded_db, site):
    """Computing a bucket again replaces its rows instead of adding more."""
    add(seeded_db, site, 5, 6.0)
    seeded_db.flush()
    rollups.compute_bucket(seeded_db, "hour", T0)
    add(seeded_db, site, 10, 7.0)
    seeded_db.flush()
    rollups.compute_bucket(seeded_db, "hour", T0)
    (row,) = rows(seeded_db, "hour")
    assert row.count == 2 and row.max == 7.0


def test_days_need_hourly_rollups_first(seeded_db, site):
    """Daily buckets come from hourly ones, so without hours there are no days."""
    add(seeded_db, site, 5, 6.0)
    seeded_db.flush()
    assert rollups.roll_up(seeded_db, "day", now=T0 + timedelta(days=2)) == 0
    rollups.roll_up_all(seeded_db, now=T0 + timedelta(days=2))
    assert len(rows(seeded_db, "day")) == 1
