"""Periodic maintenance that has nothing to do with simulated data.

Alert timeouts, data retention and token cleanup must run whether readings
come from the simulator, from real nodes, or from both, so they live here
rather than inside the simulator.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import audit, digest, rollups
from .config import settings
from .database import session_scope
from .models import (
    Actuator,
    Alert,
    AlertState,
    AuditLog,
    Channel,
    Command,
    Notification,
    Reading,
    Role,
    SensorNode,
    Site,
    StockItem,
    Task,
    User,
    ensure_utc,
    utcnow,
)
from .security import purge_expired_tokens
from .state_machine import transition

log = logging.getLogger("vertibottle.maintenance")

# Bulk deletes are comparatively expensive; run them every this many
# maintenance passes rather than every pass.
HOUSEKEEPING_EVERY = 50


def sweep_ack_timeouts(db: Session) -> list[Alert]:
    """timeoutExpired: Notification Sent -> Closed when nobody responds
    within the configured window, so alerts don't sit open forever.
    Returns the alerts it closed. Caller commits."""
    deadline = utcnow() - timedelta(seconds=settings.ALERT_ACK_TIMEOUT_SECONDS)
    stale = db.scalars(
        select(Alert).where(
            Alert.state == AlertState.notification_sent,
            Alert.notified_at < deadline,
        )
    ).all()
    for alert in stale:
        transition(alert, AlertState.closed)
        alert.close_reason = "timeout_expired"
        audit.log(db, "system", "alert_timeout_closed",
                  f"{alert.parameter.value} alert unacknowledged for "
                  f"{settings.ALERT_ACK_TIMEOUT_SECONDS}s", alert.site_id)
    if stale:
        # Sessions run autoflush=False: make the closures visible to the
        # next queries even when several sweeps share one transaction.
        db.flush()
    return list(stale)


def escalate_unacknowledged(db: Session) -> int:
    """Tell the site's coordinators about alerts nobody has acknowledged
    after ESCALATE_AFTER_SECONDS (well before the timeout closes them).
    Each alert escalates once. Returns the number escalated."""
    if not settings.ESCALATE_AFTER_SECONDS:
        return 0
    deadline = utcnow() - timedelta(seconds=settings.ESCALATE_AFTER_SECONDS)
    alerts = db.scalars(select(Alert).where(Alert.state == AlertState.notification_sent,
                                            Alert.notified_at < deadline,
                                            Alert.escalated_at.is_(None))).all()
    for alert in alerts:
        site = db.get(Site, alert.site_id)
        coordinators = db.scalars(select(User).where(
            User.organisation_id == site.organisation_id, User.active.is_(True),
            User.role.in_((Role.coordinator, Role.admin)))).all()
        for c in coordinators:
            db.add(Notification(alert_id=alert.id, site_id=site.id, channel=Channel.dashboard,
                                recipient=c.username, status="delivered",
                                message=f"ESCALATED: {alert.parameter.value} alert at "
                                        f"{site.name} has not been acknowledged."))
        alert.escalated_at = utcnow()
        audit.log(db, "system", "alert_escalated",
                  f"{alert.parameter.value} to {len(coordinators)} coordinator(s)", site.id)
    if alerts:
        db.flush()
    return len(alerts)


def remind_overdue_tasks(db: Session) -> int:
    """Record each newly overdue task once in the audit log, naming who
    should do it (the assignee, otherwise the site's operators). The site
    page highlights overdue tasks on its own."""
    now = utcnow()
    tasks = db.scalars(select(Task).where(Task.done.is_(False), Task.due_on < now,
                                          Task.reminded_at.is_(None))).all()
    for task in tasks:
        site = db.get(Site, task.site_id)
        if task.assigned_to:
            people = [db.get(User, task.assigned_to)]
        else:
            people = [u for u in site.operators if u.active]
        for person in people:
            if person is None:
                continue
            audit.log(db, "system", "task_overdue",
                      f"{site.name}: '{task.title}' reminder to {person.username}", site.id)
            _send_task_reminder(person, site, task)
        task.reminded_at = now
    if tasks:
        db.flush()
    return len(tasks)


TASK_REMINDER = {
    "en": "VertiBottle {site}: task '{title}' is overdue.",
    "fr": "VertiBottle {site} : la tâche « {title} » est en retard.",
}


def _send_task_reminder(person: User, site: Site, task: Task) -> None:
    """Text the person (or e-mail them if they have no phone), in their
    language, outside their quiet hours."""
    from . import providers
    from .notifier import _local_hour, in_quiet_hours

    if in_quiet_hours(person, _local_hour()):
        return
    text = TASK_REMINDER.get(person.language, TASK_REMINDER["en"]).format(
        site=site.name, title=task.title)
    if person.phone:
        providers.deliver(Channel.sms, person.phone, text)
    elif person.email:
        providers.deliver(Channel.email, person.email, text, subject="Overdue task")


def flag_low_stock(db: Session) -> int:
    """Audit each item once when it drops to its reorder level."""
    items = db.scalars(select(StockItem).where(StockItem.quantity <= StockItem.reorder_level,
                                               StockItem.reorder_level > 0,
                                               StockItem.low_flagged_at.is_(None))).all()
    for item in items:
        item.low_flagged_at = utcnow()
        audit.log(db, "system", "stock_low",
                  f"{item.name}: {item.quantity:g} {item.unit} left "
                  f"(reorder at {item.reorder_level:g})", item.site_id)
    if items:
        db.flush()
    return len(items)


def flag_low_batteries(db: Session) -> int:
    """Audit a node whose last heartbeat reported a battery at or below
    LOW_BATTERY_PCT, at most once a day per node. Solar nodes dip at night;
    a node that stays low needs its panel cleaned or its battery replaced."""
    threshold = settings.LOW_BATTERY_PCT
    if threshold <= 0:
        return 0
    since = utcnow() - timedelta(days=1)
    recent = set(db.scalars(select(AuditLog.detail).where(
        AuditLog.action == "battery_low", AuditLog.ts >= since)).all())
    flagged = 0
    for node in db.scalars(select(SensorNode).where(SensorNode.battery_pct <= threshold)).all():
        detail = f"{node.label} ({node.id[:8]}): battery {node.battery_pct:g}%"
        if any(d.startswith(f"{node.label} ({node.id[:8]})") for d in recent):
            continue
        audit.log(db, "system", "battery_low", detail, node.site_id)
        flagged += 1
    if flagged:
        db.flush()
    return flagged


def scheduled_state(on_minute: int, off_minute: int, minute: int) -> bool:
    """Whether a daily window [on, off) contains `minute`; it may wrap
    midnight (a light on 18:00-06:00)."""
    if on_minute <= off_minute:
        return on_minute <= minute < off_minute
    return minute >= on_minute or minute < off_minute


def run_schedules(db: Session, now: datetime | None = None) -> int:
    """Queue a command for each scheduled actuator whose wanted state differs
    from its known state, unless a manual override is in force or a command
    is already on its way. Returns commands queued."""
    from .routers.actuators import queue_command

    now = now or utcnow()
    local = now + timedelta(hours=settings.LOCAL_UTC_OFFSET_HOURS)
    minute = local.hour * 60 + local.minute
    queued = 0
    for act in db.scalars(select(Actuator).where(Actuator.schedule_on.is_not(None))):
        if act.override_until and ensure_utc(act.override_until) > now:
            continue
        want = scheduled_state(act.schedule_on, act.schedule_off, minute)
        in_flight = db.scalar(select(Command).where(Command.actuator_id == act.id,
                                                    Command.acked_at.is_(None))
                              .order_by(Command.created_at.desc()))
        target = in_flight.turn_on if in_flight else act.state
        if want != target:
            queue_command(db, act, want, "schedule")
            queued += 1
    if queued:
        db.flush()
    return queued


def prune_old_data(db: Session) -> None:
    """Discard readings (and their per-reading audit rows, the bulk of the
    audit table) older than the retention window. Alert and operator-action
    audit entries are kept regardless of age."""
    if not settings.RETENTION_HOURS:
        return
    cutoff = utcnow() - timedelta(hours=settings.RETENTION_HOURS)
    db.execute(delete(Reading).where(Reading.ts < cutoff))
    db.execute(delete(AuditLog).where(AuditLog.action == "reading", AuditLog.ts < cutoff))


def housekeeping(db: Session) -> None:
    """The slow, bulk-delete part of maintenance; run it rarely."""
    rollups.roll_up_all(db)
    prune_old_data(db)
    purge_expired_tokens(db)


class Maintenance:
    """Background loop: the timeout sweep every pass, housekeeping every
    HOUSEKEEPING_EVERY passes (including the first, so a restart cleans up
    straight away)."""

    def __init__(self) -> None:
        """Counters for housekeeping cadence and the last day a digest went out."""
        self.passes = 0
        self.last_digest_day = None
        self._task: asyncio.Task | None = None

    def run_once(self, db: Session) -> None:
        """One pass: send queued notifications, escalate and time out alerts, remind, flag,
        switch scheduled equipment, maybe send the digest, and every so often do housekeeping.
        """
        from .notifier import deliver_queued

        deliver_queued(db)
        escalate_unacknowledged(db)
        sweep_ack_timeouts(db)
        remind_overdue_tasks(db)
        flag_low_stock(db)
        flag_low_batteries(db)
        run_schedules(db)
        self._maybe_send_digest(db)
        if self.passes % HOUSEKEEPING_EVERY == 0:
            housekeeping(db)
        self.passes += 1

    def _maybe_send_digest(self, db: Session) -> None:
        """Once a day at DIGEST_HOUR (farm local time)."""
        if settings.DIGEST_HOUR < 0:
            return
        local = utcnow() + timedelta(hours=settings.LOCAL_UTC_OFFSET_HOURS)
        if local.hour == settings.DIGEST_HOUR and self.last_digest_day != local.date():
            self.last_digest_day = local.date()
            digest.send_digests(db)

    async def run(self) -> None:
        """Run a pass every MAINTENANCE_INTERVAL_SECONDS. Same resilience as
        the simulator loop: one failing pass (a dropped managed-Postgres
        connection) must not stop alert timeouts forever."""
        while True:
            db = session_scope()
            try:
                self.run_once(db)
                db.commit()
            except asyncio.CancelledError:
                db.rollback()
                raise
            except Exception:
                db.rollback()
                log.warning("maintenance pass failed; continuing", exc_info=True)
            finally:
                db.close()
            await asyncio.sleep(settings.MAINTENANCE_INTERVAL_SECONDS)

    def start(self) -> None:
        """Start the loop as a background task on the running event loop."""
        self._task = asyncio.create_task(self.run())

    def stop(self) -> None:
        """Cancel the loop, if it is running."""
        if self._task:
            self._task.cancel()
            self._task = None


maintenance = Maintenance()
