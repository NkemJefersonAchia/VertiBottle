"""Device ingestion API: how real sensor nodes deliver readings.

Nodes authenticate with their device key (see device_auth.py) and post a
batch of readings; each one goes through the same path as a simulated
reading (app/ingest.py), so storage, audit and alerting are identical.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import ingest
from ..database import get_db
from ..device_auth import current_node
from ..models import SensorNode, utcnow
from ..schemas import IngestBatch, IngestResult

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])


@router.post("", response_model=IngestResult)
def ingest_readings(body: IngestBatch, node: SensorNode = Depends(current_node),
                    db: Session = Depends(get_db)):
    site = node.site
    accepted = 0
    for item in body.readings:
        ingest.record_reading(db, site, node, item.parameter, item.value, item.ts)
        accepted += 1
    node.last_seen = utcnow()
    db.commit()
    return IngestResult(accepted=accepted)
