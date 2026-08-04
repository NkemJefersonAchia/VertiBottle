"""The one ingestion path for sensor readings (SRS 2.1 steps 6-8).

Both the simulator and the device API call `record_reading`, so a reading
from a real ESP32 is stored, audited and evaluated exactly like a
simulated one: sense -> store -> evaluate -> alert -> notify.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from . import audit, rule_engine
from .models import Parameter, Reading, SensorNode, Site, utcnow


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
