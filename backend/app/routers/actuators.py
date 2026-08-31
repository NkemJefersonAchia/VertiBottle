"""Actuators (pumps, valves, lights, fans) and manual control."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import (
    Actuator,
    ActuatorRule,
    Command,
    Parameter,
    SensorNode,
    User,
    ensure_utc,
    utcnow,
)
from ..security import THRESHOLD_MANAGERS, current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/actuators", tags=["actuators"])


class ActuatorIn(BaseModel):
    """A pump, valve, light or fan to add to a node."""
    node_id: str
    kind: Literal["pump", "valve", "light", "fan"]
    label: str = Field(min_length=1, max_length=64)
    channel: int = Field(0, ge=0, le=15)


class ScheduleIn(BaseModel):
    """Daily window as minutes after local midnight; both None clears it."""
    schedule_on: int | None = Field(None, ge=0, le=1439)
    schedule_off: int | None = Field(None, ge=0, le=1439)

    @model_validator(mode="after")
    def both_or_neither(self):
        """A schedule needs both an on and an off time; clearing it needs both empty."""
        if (self.schedule_on is None) != (self.schedule_off is None):
            raise ValueError("Give both schedule_on and schedule_off, or neither")
        return self


class SwitchIn(BaseModel):
    """A manual switch, which holds off the schedule for some minutes."""
    on: bool
    # Manual control holds off the schedule for this long.
    minutes: int = Field(60, ge=1, le=24 * 60)


class ActuatorOut(BaseModel):
    """A piece of equipment and its current state."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    node_id: str
    kind: str
    label: str
    channel: int
    state: bool
    schedule_on: int | None
    schedule_off: int | None
    pending: bool = False


def _site_nodes(db: Session, site_id: str, user: User) -> dict[str, SensorNode]:
    """The site's nodes by id, after checking the caller may see the site."""
    site = get_site_or_404(db, site_id, user)
    return {n.id: n for n in site.sensor_nodes}


def _actuator(db: Session, site_id: str, actuator_id: str, user: User) -> Actuator:
    """An actuator on one of the site's nodes, or 404. Ids from other sites get the same 404."""
    nodes = _site_nodes(db, site_id, user)
    act = db.get(Actuator, actuator_id)
    if act is None or act.node_id not in nodes:
        raise HTTPException(404, "Actuator not found")
    return act


def _out(db: Session, a: Actuator) -> ActuatorOut:
    """The actuator with `pending` set while a command to it is still unacknowledged."""
    out = ActuatorOut.model_validate(a)
    out.pending = db.scalar(select(Command.id).where(Command.actuator_id == a.id,
                                                     Command.acked_at.is_(None))) is not None
    return out


def queue_command(db: Session, act: Actuator, on: bool, source: str,
                  user: User | None = None) -> Command:
    """Queue a switch for the node, replacing any not-yet-delivered command
    for the same actuator (only the latest intent matters)."""
    for old in db.scalars(select(Command).where(Command.actuator_id == act.id,
                                                Command.delivered_at.is_(None))):
        db.delete(old)
    cmd = Command(node_id=act.node_id, actuator_id=act.id, turn_on=on, source=source,
                  issued_by=user.id if user else None)
    db.add(cmd)
    return cmd


@router.get("", response_model=list[ActuatorOut])
def list_actuators(site_id: str, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """Equipment wired to the site's nodes, by label, with whether a switch is still in flight."""
    nodes = _site_nodes(db, site_id, user)
    rows = db.scalars(select(Actuator).where(Actuator.node_id.in_(nodes))
                      .order_by(Actuator.label)).all()
    return [_out(db, a) for a in rows]


@router.post("", response_model=ActuatorOut, status_code=201)
def add_actuator(site_id: str, body: ActuatorIn, db: Session = Depends(get_db),
                 user: User = THRESHOLD_MANAGERS):
    """Register a relay channel on one of the site's nodes (pump, valve, light or fan)."""
    if body.node_id not in _site_nodes(db, site_id, user):
        raise HTTPException(400, "Unknown node_id")
    act = Actuator(**body.model_dump())
    db.add(act)
    db.commit()
    return _out(db, act)


@router.put("/{actuator_id}/schedule", response_model=ActuatorOut)
def set_schedule(site_id: str, actuator_id: str, body: ScheduleIn,
                 db: Session = Depends(get_db), user: User = THRESHOLD_MANAGERS):
    """Set or clear the daily on/off window, in minutes after local midnight. Applied by the
    maintenance loop.
    """
    act = _actuator(db, site_id, actuator_id, user)
    act.schedule_on, act.schedule_off = body.schedule_on, body.schedule_off
    audit.log(db, user.username, "actuator_scheduled",
              f"{act.label}: {body.schedule_on}-{body.schedule_off}", site_id)
    db.commit()
    return _out(db, act)


@router.post("/{actuator_id}/switch", response_model=ActuatorOut)
def switch(site_id: str, actuator_id: str, body: SwitchIn, db: Session = Depends(get_db),
           user: User = Depends(current_user)):
    """Manual on/off. Any signed-in user of the site's organisation may do
    this (an operator has to be able to stop a leaking pump)."""
    act = _actuator(db, site_id, actuator_id, user)
    queue_command(db, act, body.on, "manual", user)
    act.override_until = utcnow() + timedelta(minutes=body.minutes)
    audit.log(db, user.username, "actuator_switched",
              f"{act.label} {'on' if body.on else 'off'} for {body.minutes} min", site_id)
    db.commit()
    return _out(db, act)


class RuleIn(BaseModel):
    """Switch equipment when a parameter goes low or high."""
    parameter: Parameter
    when: Literal["low", "high"]
    turn_on: bool = True


class RuleOut(RuleIn):
    """A saved equipment rule."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    actuator_id: str


@router.get("/{actuator_id}/rules", response_model=list[RuleOut])
def list_rules(site_id: str, actuator_id: str, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Rules that switch this actuator when an alert is raised."""
    _actuator(db, site_id, actuator_id, user)
    return db.scalars(select(ActuatorRule).where(ActuatorRule.actuator_id == actuator_id)).all()


@router.post("/{actuator_id}/rules", response_model=RuleOut, status_code=201)
def add_rule(site_id: str, actuator_id: str, body: RuleIn, db: Session = Depends(get_db),
             user: User = THRESHOLD_MANAGERS):
    """Switch this actuator when the parameter goes low or high, e.g. start the pump when the
    water level is low.
    """
    act = _actuator(db, site_id, actuator_id, user)
    rule = ActuatorRule(actuator_id=act.id, **body.model_dump())
    db.add(rule)
    audit.log(db, user.username, "actuator_rule_added",
              f"{act.label}: {body.parameter.value} {body.when} -> "
              f"{'on' if body.turn_on else 'off'}", site_id)
    db.commit()
    return rule


@router.delete("/{actuator_id}/rules/{rule_id}", status_code=204)
def delete_rule(site_id: str, actuator_id: str, rule_id: str, db: Session = Depends(get_db),
                user: User = THRESHOLD_MANAGERS):
    """Remove one switching rule from this actuator."""
    _actuator(db, site_id, actuator_id, user)
    rule = db.get(ActuatorRule, rule_id)
    if rule is None or rule.actuator_id != actuator_id:
        raise HTTPException(404, "Rule not found")
    db.delete(rule)
    db.commit()


def runtime_hours(db: Session, act: Actuator, since: datetime, until: datetime) -> float:
    """Hours the actuator was on between `since` and `until`, from the
    commands the node acknowledged. Unacknowledged commands never ran."""
    cmds = db.scalars(select(Command).where(Command.actuator_id == act.id,
                                            Command.acked_at.is_not(None),
                                            Command.acked_at < until)
                      .order_by(Command.acked_at)).all()
    on_since, total = None, timedelta()
    for c in cmds:
        at = max(ensure_utc(c.acked_at), since)
        if c.turn_on and on_since is None:
            on_since = at
        elif not c.turn_on and on_since is not None:
            total += at - on_since
            on_since = None
    if on_since is not None:
        total += until - on_since
    return round(total.total_seconds() / 3600, 2)


@router.get("/runtime")
def runtime(site_id: str, days: int = 7, db: Session = Depends(get_db),
            user: User = Depends(current_user)):
    """On-time per actuator over the last `days` days: pump wear, light
    hours and, with a wattage, a rough energy figure."""
    nodes = _site_nodes(db, site_id, user)
    until = utcnow()
    since = until - timedelta(days=max(1, min(days, 90)))
    acts = db.scalars(select(Actuator).where(Actuator.node_id.in_(nodes))).all()
    return [{"id": a.id, "label": a.label, "kind": a.kind,
             "hours": runtime_hours(db, a, since, until)} for a in acts]
