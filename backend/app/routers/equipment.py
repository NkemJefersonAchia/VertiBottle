"""Equipment register: what is installed at a site and when it needs attention."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Cost, Equipment, ServiceRecord, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/equipment", tags=["equipment"])


def _past(value: date | None) -> date | None:
    """Work that was done cannot have a date to come. One day is allowed for time zones."""
    if value is not None and value > utcnow().date() + timedelta(days=1):
        raise ValueError("the date is in the future")
    return value


class EquipmentIn(BaseModel):
    """A thing to look after. `serviced_on` is its last service, or the day it was installed."""
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["pump", "filter", "probe", "solar", "tank", "tool", "other"]
    service_every_days: int | None = Field(None, ge=1, le=3650)
    serviced_on: date | None = None
    notes: str | None = Field(None, max_length=500)

    _serviced_in_the_past = field_validator("serviced_on")(_past)


class EquipmentOut(BaseModel):
    """A piece of equipment and whether it needs attention."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    kind: str
    status: str
    fault: str | None
    service_every_days: int | None
    serviced_on: date
    next_service_on: date | None
    service_due: bool
    notes: str | None


def _urgency(item: Equipment) -> tuple:
    """Broken things first, then by service date, then what needs no service."""
    return (item.status != "broken", item.next_service_on or date.max, item.name)


@router.get("", response_model=list[EquipmentOut])
def list_equipment(site_id: str, include_retired: bool = False, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """The site's equipment, what needs attention first."""
    get_site_or_404(db, site_id, user)
    q = select(Equipment).where(Equipment.site_id == site_id)
    if not include_retired:
        q = q.where(Equipment.status != "retired")
    items = db.scalars(q).all()
    return sorted(items, key=_urgency)


@router.post("", response_model=EquipmentOut, status_code=201)
def add_equipment(site_id: str, body: EquipmentIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Add a piece of equipment to the site's register."""
    site = get_site_or_404(db, site_id, user)
    item = Equipment(site_id=site.id, **body.model_dump(exclude={"serviced_on"}),
                     serviced_on=body.serviced_on or utcnow().date())
    db.add(item)
    audit.log(db, user.username, "equipment_added", f"{site.name}: {body.name}", site.id)
    db.commit()
    return item


class ServiceIn(BaseModel):
    """Work done on a piece of equipment."""
    work: str = Field(min_length=1, max_length=200)
    cost: int | None = Field(None, ge=0, le=10**9)
    done_on: date | None = None

    _done_in_the_past = field_validator("done_on")(_past)


def _in_use(db: Session, site_id: str, item_id: str, user: User) -> Equipment:
    """Equipment that can still be worked on: 409 once it is retired."""
    item = _equipment_or_404(db, site_id, item_id, user)
    if item.status == "retired":
        raise HTTPException(409, "This equipment is retired")
    return item


def _equipment_or_404(db: Session, site_id: str, item_id: str, user: User) -> Equipment:
    """A piece of equipment at the site, or 404."""
    get_site_or_404(db, site_id, user)
    item = db.get(Equipment, item_id)
    if item is None or item.site_id != site_id:
        raise HTTPException(404, "Equipment not found")
    return item


@router.post("/{item_id}/services", response_model=EquipmentOut, status_code=201)
def record_service(site_id: str, item_id: str, body: ServiceIn, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """Record a service or repair. The next service counts from here.

    A cost is also logged under the site's equipment costs, so do not enter it twice.
    """
    item = _in_use(db, site_id, item_id, user)
    done_on = body.done_on or utcnow().date()
    db.add(ServiceRecord(equipment_id=item.id, work=body.work, cost=body.cost, done_on=done_on,
                         recorded_by=user.id))
    if body.cost:
        db.add(Cost(site_id=site_id, category="equipment", amount=body.cost,
                    note=f"{item.name}: {body.work}"[:200], recorded_by=user.id,
                    spent_on=datetime.combine(done_on, time(12), UTC)))
    audit.log(db, user.username, "equipment_serviced", f"{item.name}: {body.work}", site_id)
    if item.status == "broken" and done_on >= item.serviced_on:
        item.status, item.fault = "working", None
    item.serviced_on = max(item.serviced_on, done_on)
    db.commit()
    return item


class ServiceOut(BaseModel):
    """One entry in the service history."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    work: str
    cost: int | None
    done_on: date


@router.get("/{item_id}/services", response_model=list[ServiceOut])
def list_services(site_id: str, item_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Everything done on this equipment, newest first."""
    item = _equipment_or_404(db, site_id, item_id, user)
    return db.scalars(select(ServiceRecord).where(ServiceRecord.equipment_id == item.id)
                      .order_by(ServiceRecord.done_on.desc(), ServiceRecord.id)).all()


class FaultIn(BaseModel):
    """What is wrong."""
    fault: str = Field(min_length=1, max_length=200)


@router.post("/{item_id}/broken", response_model=EquipmentOut)
def report_broken(site_id: str, item_id: str, body: FaultIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Mark equipment as broken. Recording the repair as a service marks it working again."""
    item = _in_use(db, site_id, item_id, user)
    item.status, item.fault = "broken", body.fault
    audit.log(db, user.username, "equipment_broken", f"{item.name}: {body.fault}", site_id)
    db.commit()
    return item


@router.post("/{item_id}/retire", response_model=EquipmentOut)
def retire_equipment(site_id: str, item_id: str, db: Session = Depends(get_db),
                     user: User = Depends(current_user)):
    """Take equipment out of use. Its service history is kept."""
    item = _in_use(db, site_id, item_id, user)
    item.status = "retired"
    audit.log(db, user.username, "equipment_retired", item.name, site_id)
    db.commit()
    return item


class EquipmentUpdate(BaseModel):
    """Changes to a register entry. Send `service_every_days: null` to stop regular service."""
    name: str | None = Field(None, min_length=1, max_length=120)
    service_every_days: int | None = Field(None, ge=1, le=3650)
    notes: str | None = Field(None, max_length=500)


@router.patch("/{item_id}", response_model=EquipmentOut)
def update_equipment(site_id: str, item_id: str, body: EquipmentUpdate,
                     db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Change the name, service interval or notes. Fields left out stay as they are."""
    item = _in_use(db, site_id, item_id, user)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name", item.name) is None:
        raise HTTPException(422, "name cannot be empty")
    for field, value in changes.items():
        setattr(item, field, value)
    db.commit()
    return item
