"""Periodic maintenance that has nothing to do with simulated data.

Alert timeouts, data retention and token cleanup must run whether readings
come from the simulator, from real nodes, or from both, so they live here
rather than inside the simulator.
"""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import audit, rollups
from .config import settings
from .database import session_scope
from .models import Alert, AlertState, AuditLog, Reading, utcnow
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

    def __init__(self):
        self.passes = 0
        self._task: asyncio.Task | None = None

    def run_once(self, db: Session) -> None:
        sweep_ack_timeouts(db)
        if self.passes % HOUSEKEEPING_EVERY == 0:
            housekeeping(db)
        self.passes += 1

    async def run(self):
        # Same resilience as the simulator loop: one failing pass (a dropped
        # managed-Postgres connection) must not stop alert timeouts forever.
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

    def start(self):
        self._task = asyncio.create_task(self.run())

    def stop(self):
        if self._task:
            self._task.cancel()


maintenance = Maintenance()
