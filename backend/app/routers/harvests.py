"""Harvest log: record what each site produced."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Batch, Harvest, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/harvests", tags=["harvests"])


class HarvestIn(BaseModel):
    """Produce picked."""
    crop_name: str = Field(min_length=1, max_length=64)
    quantity_kg: float = Field(gt=0, le=100000)
    harvested_on: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    batch_id: str | None = None


class HarvestOut(HarvestIn):
    """A recorded harvest."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    harvested_on: datetime
    recorded_by: str | None


@router.get("", response_model=list[HarvestOut])
def list_harvests(site_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Harvests at the site, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Harvest).where(Harvest.site_id == site_id)
                      .order_by(Harvest.harvested_on.desc())).all()


@router.post("", response_model=HarvestOut, status_code=201)
def record_harvest(site_id: str, body: HarvestIn, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """Log a harvest in kg, optionally against a batch at the same site."""
    site = get_site_or_404(db, site_id, user)
    if body.batch_id:
        batch = db.get(Batch, body.batch_id)
        if batch is None or batch.site_id != site.id:
            raise HTTPException(400, "Unknown batch_id")
    harvest = Harvest(site_id=site.id, recorded_by=user.id,
                      **body.model_dump(exclude={"harvested_on"}),
                      harvested_on=body.harvested_on or utcnow())
    db.add(harvest)
    audit.log(db, user.username, "harvest_recorded",
              f"{site.name}: {body.quantity_kg:g} kg {body.crop_name}", site.id)
    db.commit()
    return harvest


@router.delete("/{harvest_id}", status_code=204)
def delete_harvest(site_id: str, harvest_id: str, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """Remove a harvest logged by mistake."""
    site = get_site_or_404(db, site_id, user)
    harvest = db.get(Harvest, harvest_id)
    if harvest is None or harvest.site_id != site.id:
        raise HTTPException(404, "Harvest not found")
    db.delete(harvest)
    audit.log(db, user.username, "harvest_deleted", f"{site.name}: {harvest.crop_name}", site.id)
    db.commit()


class YieldSummary(BaseModel):
    """How many harvests and kilograms a crop has given."""
    crop_name: str
    harvests: int
    total_kg: float


@router.get("/summary", response_model=list[YieldSummary])
def yield_summary(site_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Total yield per crop at this site."""
    get_site_or_404(db, site_id, user)
    rows = db.execute(select(Harvest.crop_name, func.count(), func.sum(Harvest.quantity_kg))
                      .where(Harvest.site_id == site_id)
                      .group_by(Harvest.crop_name)
                      .order_by(func.sum(Harvest.quantity_kg).desc())).all()
    return [YieldSummary(crop_name=c, harvests=n, total_kg=round(t, 2)) for c, n, t in rows]
