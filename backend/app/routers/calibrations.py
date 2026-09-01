"""Probe calibration log per sensor node."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Calibration, Parameter, SensorNode, User
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/nodes/{node_id}/calibrations",
                   tags=["calibrations"])


class CalibrationIn(BaseModel):
    """A probe checked against a reference solution."""
    parameter: Parameter
    reference_value: float = Field(allow_inf_nan=False)  # e.g. the pH 7.00 buffer
    measured_value: float = Field(allow_inf_nan=False)   # what the probe read in it


class CalibrationOut(CalibrationIn):
    """A saved calibration and the offset it gives."""
    id: str
    offset: float
    done_at: datetime
    done_by: str | None


def _node(db: Session, site_id: str, node_id: str, user: User) -> SensorNode:
    """A node at the site, or 404."""
    site = get_site_or_404(db, site_id, user)
    node = next((n for n in site.sensor_nodes if n.id == node_id), None)
    if node is None:
        raise HTTPException(404, "Node not found")
    return node


def _out(c: Calibration) -> CalibrationOut:
    """The calibration as returned by the API, with its computed offset."""
    return CalibrationOut(id=c.id, parameter=c.parameter, reference_value=c.reference_value,
                          measured_value=c.measured_value, offset=c.offset,
                          done_at=c.done_at, done_by=c.done_by)


@router.get("", response_model=list[CalibrationOut])
def list_calibrations(site_id: str, node_id: str, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    """The node's calibrations, newest first. The newest per parameter is the one applied to
    incoming readings.
    """
    _node(db, site_id, node_id, user)
    rows = db.scalars(select(Calibration).where(Calibration.node_id == node_id)
                      .order_by(Calibration.done_at.desc())).all()
    return [_out(c) for c in rows]


@router.post("", response_model=CalibrationOut, status_code=201)
def record_calibration(site_id: str, node_id: str, body: CalibrationIn,
                       db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Record a probe check against a reference solution. From now on the node's readings for
    that parameter are corrected by the offset.
    """
    node = _node(db, site_id, node_id, user)
    cal = Calibration(node_id=node.id, done_by=user.id, **body.model_dump())
    db.add(cal)
    db.flush()
    audit.log(db, user.username, "probe_calibrated",
              f"{node.label} {body.parameter.value}: offset {cal.offset:+g}", site_id)
    db.commit()
    return _out(cal)
