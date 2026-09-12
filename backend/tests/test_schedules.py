"""Tests for equipment schedules."""

from datetime import UTC, datetime

from app import maintenance
from app.config import settings
from app.models import Actuator, Command
from tests.conftest import get_site


def test_window_wraps_midnight():
    """Schedules work both within a day and across midnight."""
    assert maintenance.scheduled_state(18 * 60, 6 * 60, 23 * 60)
    assert not maintenance.scheduled_state(18 * 60, 6 * 60, 12 * 60)
    assert maintenance.scheduled_state(6 * 60, 18 * 60, 12 * 60)


def test_schedule_queues_one_command(seeded_db, monkeypatch):
    """A schedule queues one command when the state should change, not one per pass."""
    monkeypatch.setattr(settings, "LOCAL_UTC_OFFSET_HOURS", 0)
    seeded_db.query(Actuator).delete()  # drop the seeded demo equipment
    site = get_site(seeded_db, "GSS Maroua")
    act = Actuator(node_id=site.sensor_node.id, kind="light", label="Grow light",
                   schedule_on=6 * 60, schedule_off=18 * 60)
    seeded_db.add(act)
    seeded_db.commit()
    noon = datetime(2026, 8, 8, 12, tzinfo=UTC)
    assert maintenance.run_schedules(seeded_db, noon) == 1
    assert maintenance.run_schedules(seeded_db, noon) == 0
    assert seeded_db.query(Command).one().turn_on is True


def test_override_holds_off_the_schedule(seeded_db, monkeypatch):
    """No scheduled command is queued while a manual override is in force."""
    from datetime import timedelta
    monkeypatch.setattr(settings, "LOCAL_UTC_OFFSET_HOURS", 0)
    seeded_db.query(Actuator).delete()
    site = get_site(seeded_db, "GSS Maroua")
    now = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
    seeded_db.add(Actuator(node_id=site.sensor_node.id, kind="light", label="Grow light",
                           schedule_on=6 * 60, schedule_off=18 * 60,
                           override_until=now + timedelta(minutes=30)))
    seeded_db.flush()
    assert maintenance.run_schedules(seeded_db, now=now) == 0


def test_no_command_when_already_in_the_wanted_state(seeded_db, monkeypatch):
    """Equipment already on during its window gets no command."""
    monkeypatch.setattr(settings, "LOCAL_UTC_OFFSET_HOURS", 0)
    seeded_db.query(Actuator).delete()
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Actuator(node_id=site.sensor_node.id, kind="light", label="Grow light",
                           schedule_on=6 * 60, schedule_off=18 * 60, state=True))
    seeded_db.flush()
    now = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
    assert maintenance.run_schedules(seeded_db, now=now) == 0
    assert seeded_db.query(Command).count() == 0


def test_schedule_uses_local_time(seeded_db, monkeypatch):
    """The schedule is read in local time: 05:30 UTC is 06:30 at UTC+1."""
    monkeypatch.setattr(settings, "LOCAL_UTC_OFFSET_HOURS", 1)
    seeded_db.query(Actuator).delete()
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Actuator(node_id=site.sensor_node.id, kind="light", label="Grow light",
                           schedule_on=6 * 60, schedule_off=18 * 60))
    seeded_db.flush()
    now = datetime(2026, 8, 3, 5, 30, tzinfo=UTC)
    assert maintenance.run_schedules(seeded_db, now=now) == 1


def test_window_includes_start_and_excludes_end():
    """The on minute is inside the window and the off minute is not."""
    assert maintenance.scheduled_state(360, 1080, 360)
    assert not maintenance.scheduled_state(360, 1080, 1080)
