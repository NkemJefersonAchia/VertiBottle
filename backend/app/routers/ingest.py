"""Device ingestion API: how real sensor nodes deliver readings.

Nodes authenticate with their device key (see device_auth.py) and post a
batch of readings; each one goes through the same path as a simulated
reading (app/ingest.py), so storage, audit and alerting are identical.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import audit, ingest
from ..database import get_db
from ..device_auth import current_node
from ..models import SensorNode, utcnow
from ..schemas import IngestBatch, IngestRejection, IngestResult

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])


@router.post("", response_model=IngestResult)
def ingest_readings(body: IngestBatch, node: SensorNode = Depends(current_node),
                    db: Session = Depends(get_db)):
    site = node.site
    accepted, rejected = 0, []
    for index, item in enumerate(body.readings):
        reason = ingest.implausible(item.parameter, item.value)
        if reason:
            rejected.append(IngestRejection(index=index, reason=reason))
            continue
        ingest.record_reading(db, site, node, item.parameter, item.value, item.ts)
        accepted += 1
    if rejected:
        audit.log(db, "system", "readings_rejected",
                  f"{node.label}: {len(rejected)} implausible value(s), first: "
                  f"{rejected[0].reason}", site.id)
    # Even an all-rejected batch proves the node is alive and talking.
    node.last_seen = utcnow()
    db.commit()
    return IngestResult(accepted=accepted, rejected=rejected)
