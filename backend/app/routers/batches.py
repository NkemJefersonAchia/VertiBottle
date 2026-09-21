"""Planting batches: what is growing at each site and when it is due."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, yields
from ..database import get_db
from ..models import Batch, Harvest, PlantLoss, User, ensure_utc, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/batches", tags=["batches"])


class BatchIn(BaseModel):
    """A new planting."""
    crop_name: str = Field(min_length=1, max_length=64)
    plants: int = Field(gt=0, le=100000)
    planted_on: datetime | None = None
    days_to_harvest: int = Field(45, ge=1, le=730)
    notes: str | None = Field(None, max_length=500)


class BatchUpdate(BaseModel):
    """Changes to a batch's status, timing or notes."""
    status: Literal["growing", "harvested", "failed"] | None = None
    days_to_harvest: int | None = Field(None, ge=1, le=730)
    notes: str | None = Field(None, max_length=500)


class LossIn(BaseModel):
    """Plants that died or were pulled out."""
    plants: int = Field(gt=0, le=100000)
    reason: str | None = Field(None, max_length=120)


class LossOut(BaseModel):
    """One recorded loss."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    plants: int
    reason: str | None
    lost_at: datetime


class BatchOut(BaseModel):
    """A batch with its stage and expected harvest date."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    crop_name: str
    plants: int
    planted_on: datetime
    days_to_harvest: int
    expected_harvest: datetime
    days_left: int
    status: str
    stage: str
    notes: str | None
    harvested_kg: float
    grams_per_plant: float | None = None
    plants_lost: int = 0
    survival_percent: float = 100.0


def _lost(db: Session, batch_id: str) -> int:
    """How many of the batch's plants have been lost so far."""
    return db.scalar(select(func.sum(PlantLoss.plants))
                     .where(PlantLoss.batch_id == batch_id)) or 0


def _out(db: Session, b: Batch) -> BatchOut:
    """The batch as returned by the API, with its yield and survival worked out."""
    lost = _lost(db, b.id)
    kg = db.scalar(select(func.sum(Harvest.quantity_kg)).where(Harvest.batch_id == b.id)) or 0
    left = (b.expected_harvest - utcnow()).days
    return BatchOut(id=b.id, crop_name=b.crop_name, plants=b.plants,
                    planted_on=ensure_utc(b.planted_on), days_to_harvest=b.days_to_harvest,
                    expected_harvest=b.expected_harvest, days_left=max(left, 0),
                    status=b.status, stage=b.stage, notes=b.notes, harvested_kg=round(kg, 2),
                    grams_per_plant=round(kg * 1000 / b.plants, 1) if kg and b.plants else None,
                    plants_lost=lost,
                    survival_percent=round((b.plants - lost) * 100 / b.plants, 1))


def _batch_or_404(db: Session, site_id: str, batch_id: str) -> Batch:
    batch = db.get(Batch, batch_id)
    if batch is None or batch.site_id != site_id:
        raise HTTPException(404, "Batch not found")
    return batch


@router.get("", response_model=list[BatchOut])
def list_batches(site_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """The site's batches, most recently planted first."""
    get_site_or_404(db, site_id, user)
    rows = db.scalars(select(Batch).where(Batch.site_id == site_id)
                      .order_by(Batch.planted_on.desc())).all()
    return [_out(db, b) for b in rows]


class ForecastOut(BaseModel):
    """What a growing batch should still give. Null when the crop has no weighed harvest yet."""
    model_config = ConfigDict(from_attributes=True)
    batch_id: str
    crop_name: str
    expected_on: datetime
    plants_alive: int
    grams_per_plant: float | None
    expected_kg: float | None


@router.get("/forecast", response_model=list[ForecastOut])
def harvest_forecast(site_id: str, db: Session = Depends(get_db),
                     user: User = Depends(current_user)):
    """What the growing batches should give, soonest first."""
    return yields.forecast(db, get_site_or_404(db, site_id, user))


@router.post("", response_model=BatchOut, status_code=201)
def create_batch(site_id: str, body: BatchIn, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Record a new planting."""
    site = get_site_or_404(db, site_id, user)
    batch = Batch(site_id=site.id, **body.model_dump(exclude={"planted_on"}),
                  planted_on=body.planted_on or utcnow())
    db.add(batch)
    audit.log(db, user.username, "batch_planted",
              f"{site.name}: {body.plants} {body.crop_name}", site.id)
    db.commit()
    return _out(db, batch)


@router.patch("/{batch_id}", response_model=BatchOut)
def update_batch(site_id: str, batch_id: str, body: BatchUpdate,
                 db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Change a batch's status, timing or notes."""
    get_site_or_404(db, site_id, user)
    batch = _batch_or_404(db, site_id, batch_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(batch, field, value)
    db.commit()
    return _out(db, batch)


@router.post("/{batch_id}/losses", response_model=BatchOut, status_code=201)
def record_loss(site_id: str, batch_id: str, body: LossIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Record plants lost before harvest. Returns the batch with its new survival rate."""
    get_site_or_404(db, site_id, user)
    batch = _batch_or_404(db, site_id, batch_id)
    if batch.status != "growing":
        raise HTTPException(409, "This batch is no longer growing")
    left = batch.plants - _lost(db, batch.id)
    if body.plants > left:
        raise HTTPException(409, f"Only {left} plants are left in this batch")
    db.add(PlantLoss(batch_id=batch.id, recorded_by=user.id, **body.model_dump()))
    audit.log(db, user.username, "plants_lost",
              f"{batch.crop_name}: {body.plants} lost ({body.reason or 'no reason given'})",
              site_id)
    db.commit()
    return _out(db, batch)


@router.get("/{batch_id}/losses", response_model=list[LossOut])
def list_losses(site_id: str, batch_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Every loss recorded for the batch, newest first."""
    get_site_or_404(db, site_id, user)
    _batch_or_404(db, site_id, batch_id)
    return db.scalars(select(PlantLoss).where(PlantLoss.batch_id == batch_id)
                      .order_by(PlantLoss.lost_at.desc())).all()
