"""Device ingestion API: how real sensor nodes deliver readings.

Nodes authenticate with their device key (see device_auth.py) and post a
batch of readings; each one goes through the same path as a simulated
reading (app/ingest.py), so storage, audit and alerting are identical.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, ingest
from ..database import get_db
from ..device_auth import current_node
from ..models import Actuator, Command, SensorNode, utcnow
from ..schemas import Heartbeat, IngestBatch, IngestRejection, IngestResult

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])


@router.post("", response_model=IngestResult)
def ingest_readings(body: IngestBatch, node: SensorNode = Depends(current_node),
                    db: Session = Depends(get_db)):
    """Accept a batch of readings from an authenticated node. Each reading is checked on its own;
    the response says how many were stored and why the rest were rejected.
    """
    site = node.site
    accepted, rejected = 0, []
    # Oldest first, so a node flushing a backlog after a GSM outage replays
    # history in the order it happened.
    offsets = ingest.calibration_offsets(db, node)
    order = sorted(range(len(body.readings)),
                   key=lambda i: ingest.normalise_ts(body.readings[i].ts))
    for index in order:
        item = body.readings[index]
        # Plausibility is judged on the raw probe output; the stored value
        # is corrected by the node's latest calibration for that parameter.
        value = round(item.value + offsets.get(item.parameter, 0.0), 4)
        ts = ingest.normalise_ts(item.ts)
        reason = (ingest.implausible(item.parameter, item.value)
                  or ingest.bad_timestamp(ts)
                  or ("duplicate reading" if ingest.is_duplicate(db, node, item.parameter, ts)
                      else None))
        if reason:
            rejected.append(IngestRejection(index=index, reason=reason))
            continue
        # A reading older than the newest one on its channel is history: keep
        # it for the charts and export, but don't let stale data move the
        # alert state machine backwards.
        newest = ingest.latest_ts(db, site.id, item.parameter)
        ingest.record_reading(db, site, node, item.parameter, value, ts,
                              evaluate=newest is None or ts >= newest)
        accepted += 1
    rejected.sort(key=lambda r: r.index)
    if rejected:
        audit.log(db, "system", "readings_rejected",
                  f"{node.label}: {len(rejected)} reading(s) rejected, first: "
                  f"{rejected[0].reason}", site.id)
    # Even an all-rejected batch proves the node is alive and talking.
    node.last_seen = utcnow()
    db.commit()
    return IngestResult(accepted=accepted, rejected=rejected)


class NodeCommand(BaseModel):
    """An instruction to switch one output on a node."""
    id: str
    channel: int
    on: bool


class HeartbeatReply(BaseModel):
    """Commands waiting for the node."""
    commands: list[NodeCommand] = []


@router.post("/heartbeat", response_model=HeartbeatReply)
def heartbeat(body: Heartbeat, node: SensorNode = Depends(current_node),
              db: Session = Depends(get_db)):
    """'Still alive' plus device telemetry. Lets a node that has nothing to
    report (sensor warm-up, a reading cadence slower than the offline
    window) stay online, and tells admins about flat batteries and weak
    signal before the node goes silent.

    The reply carries any switch commands queued for the node; it should
    carry them out and acknowledge each one."""
    now = utcnow()
    node.last_seen = now
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(node, field, value)
    pending = db.execute(
        select(Command, Actuator.channel).join(Actuator, Actuator.id == Command.actuator_id)
        .where(Command.node_id == node.id, Command.acked_at.is_(None))
        .order_by(Command.created_at)).all()
    for cmd, _ in pending:
        cmd.delivered_at = cmd.delivered_at or now
    db.commit()
    return HeartbeatReply(commands=[NodeCommand(id=c.id, channel=ch, on=c.turn_on)
                                    for c, ch in pending])


@router.post("/commands/{command_id}/ack", status_code=204)
def ack_command(command_id: str, node: SensorNode = Depends(current_node),
                db: Session = Depends(get_db)):
    """The node has switched the relay; record the new actuator state."""
    cmd = db.get(Command, command_id)
    if cmd is None or cmd.node_id != node.id:
        raise HTTPException(404, "Command not found")
    if cmd.acked_at is None:
        cmd.acked_at = utcnow()
        actuator = db.get(Actuator, cmd.actuator_id)
        actuator.state = cmd.turn_on
        db.commit()
