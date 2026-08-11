"""The one ingestion path for sensor readings (SRS 2.1 steps 6-8).

Both the simulator and the device API call `record_reading`, so a reading
from a real ESP32 is stored, audited and evaluated exactly like a
simulated one: sense -> store -> evaluate -> alert -> notify.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, rule_engine
from .config import settings
from .models import Calibration, Parameter, Reading, SensorNode, Site, utcnow

# Values a working probe can physically report. Anything outside is a
# broken or disconnected sensor (a floating pH input reads ~0 or ~14+, a
# DS18B20 with a bad pull-up reports 85 °C or -127 °C). Such readings are
# rejected rather than stored, so a hardware fault cannot raise a crop
# alert; the node's health still shows it reporting.
PLAUSIBLE: dict[Parameter, tuple[float, float]] = {
    Parameter.ph: (0.0, 14.0),
    Parameter.ec: (0.0, 20000.0),        # µS/cm
    Parameter.water_temp: (-5.0, 60.0),  # °C
    Parameter.air_temp: (-30.0, 70.0),   # °C
    Parameter.humidity: (0.0, 100.0),    # %RH
    Parameter.water_level: (0.0, 500.0),  # cm
    Parameter.light: (0.0, 200000.0),    # lux (full sun is ~100k)
}

# The two classic DS18B20 error values, reported when the bus fails.
_DS18B20_ERRORS = {85.0, -127.0}


def implausible(parameter: Parameter, value: float) -> str | None:
    """Why a value cannot be a real measurement, or None if it can."""
    if parameter in (Parameter.water_temp, Parameter.air_temp) and value in _DS18B20_ERRORS:
        return f"{value:g} is a temperature-probe error code"
    lo, hi = PLAUSIBLE[parameter]
    if not lo <= value <= hi:
        return f"{value:g} is outside the physical range {lo:g}-{hi:g}"
    return None


def calibration_offsets(db: Session, node: SensorNode) -> dict[Parameter, float]:
    """The most recent calibration offset per parameter for this node."""
    offsets: dict[Parameter, float] = {}
    for cal in db.scalars(select(Calibration).where(Calibration.node_id == node.id)
                          .order_by(Calibration.done_at.desc())):
        offsets.setdefault(cal.parameter, cal.offset)
    return offsets


def normalise_ts(ts: datetime | None) -> datetime:
    """Arrival time when absent; naive timestamps are taken as UTC (nodes
    run on UTC, and ESP32 NTP clients have no time zone)."""
    if ts is None:
        return utcnow()
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


def bad_timestamp(ts: datetime) -> str | None:
    """Why a device timestamp is unacceptable, or None if it is fine: too far in the future (clock
    skew) or older than the retention window.
    """
    now = utcnow()
    if ts > now + timedelta(seconds=settings.INGEST_MAX_CLOCK_SKEW_SECONDS):
        return "timestamp is in the future (check the node's clock)"
    if settings.RETENTION_HOURS and ts < now - timedelta(hours=settings.RETENTION_HOURS):
        return "timestamp is older than the retention window"
    return None


def latest_ts(db: Session, site_id: str, parameter: Parameter) -> datetime | None:
    """Newest reading time for a parameter at a site, as aware UTC, or None if there is none yet."""
    ts = db.scalar(select(func.max(Reading.ts)).where(Reading.site_id == site_id,
                                                      Reading.parameter == parameter))
    return ts.replace(tzinfo=UTC) if ts is not None and ts.tzinfo is None else ts


def is_duplicate(db: Session, node: SensorNode, parameter: Parameter, ts: datetime) -> bool:
    """True if this node already sent this parameter at exactly this time. Nodes resend batches
    after a lost response, so duplicates are expected and skipped.
    """
    return db.scalar(select(Reading.id).where(Reading.node_id == node.id,
                                              Reading.parameter == parameter,
                                              Reading.ts == ts).limit(1)) is not None


def record_reading(db: Session, site: Site, node: SensorNode, parameter: Parameter,
                   value: float, ts: datetime | None = None, *,
                   evaluate: bool = True) -> Reading:
    """Store one reading, audit it (FR 8.1) and, unless told otherwise, run
    the rule engine on it (immediately after the write, SRS 2.1 step 8).
    Caller commits."""
    reading = Reading(site_id=site.id, node_id=node.id, parameter=parameter, value=value,
                      ts=ts or utcnow())
    db.add(reading)
    audit.log(db, "system", "reading", f"{parameter.value}={value:g}", site.id)
    if evaluate:
        rule_engine.evaluate(db, reading, site)
    db.flush()  # later readings in the same batch must see this one
    return reading
