"""Periodic maintenance that has nothing to do with simulated data.

Alert timeouts, data retention and token cleanup must run whether readings
come from the simulator, from real nodes, or from both, so they live here
rather than inside the simulator.
"""

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import audit
from .config import settings
from .models import Alert, AlertState, AuditLog, Reading, utcnow
from .security import purge_expired_tokens
from .state_machine import transition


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
    prune_old_data(db)
    purge_expired_tokens(db)
