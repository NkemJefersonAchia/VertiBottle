"""Minimal Prometheus exposition without a client library.

Counters are kept in-process (per worker); gauges are read from the
database at scrape time.
"""

from collections import Counter
from threading import Lock

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Alert, AlertState, Reading, SensorNode, Site

_lock = Lock()
_requests: Counter = Counter()


def count_request(method: str, status: int) -> None:
    """Count one finished request by method and status class (2xx, 4xx...)."""
    with _lock:
        _requests[(method, status // 100)] += 1


def render(db: Session) -> str:
    """The /metrics page in Prometheus text format: request counters plus gauges read from the
    database.
    """
    lines = ["# TYPE vertibottle_http_requests_total counter"]
    with _lock:
        for (method, cls), n in sorted(_requests.items()):
            lines.append(f'vertibottle_http_requests_total{{method="{method}",'
                         f'status="{cls}xx"}} {n}')
    open_alerts = db.scalar(select(func.count(Alert.id)).where(Alert.state.in_(
        (AlertState.alert_raised, AlertState.notification_sent, AlertState.acknowledged))))
    gauges = {
        "vertibottle_sites_active": db.scalar(
            select(func.count(Site.id)).where(Site.active.is_(True))),
        "vertibottle_nodes": db.scalar(select(func.count(SensorNode.id))),
        "vertibottle_alerts_open": open_alerts,
        "vertibottle_readings_stored": db.scalar(select(func.count(Reading.id))),
    }
    for name, value in gauges.items():
        lines += [f"# TYPE {name} gauge", f"{name} {value or 0}"]
    return "\n".join(lines) + "\n"
