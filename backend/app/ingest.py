"""The one ingestion path for sensor readings (SRS 2.1 steps 6-8).

Both the simulator and the device API call `record_reading`, so a reading
from a real ESP32 is stored, audited and evaluated exactly like a
simulated one: sense -> store -> evaluate -> alert -> notify.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from . import audit, rule_engine
from .models import Parameter, Reading, SensorNode, Site, utcnow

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


def record_reading(db: Session, site: Site, node: SensorNode, parameter: Parameter,
                   value: float, ts: datetime | None = None) -> Reading:
    """Store one reading, audit it (FR 8.1) and run the rule engine on it
    (immediately after the write, SRS 2.1 step 8). Caller commits."""
    reading = Reading(site_id=site.id, node_id=node.id, parameter=parameter, value=value,
                      ts=ts or utcnow())
    db.add(reading)
    audit.log(db, "system", "reading", f"{parameter.value}={value:g}", site.id)
    rule_engine.evaluate(db, reading, site)
    return reading
