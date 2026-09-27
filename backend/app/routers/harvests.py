"""Harvest log: record what each site produced."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Batch, Harvest, User, ensure_utc, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404
from .issues import active_withholding

router = APIRouter(prefix="/api/v1/sites/{site_id}/harvests", tags=["harvests"])


class HarvestIn(BaseModel):
    """Produce picked."""
    crop_name: str = Field(min_length=1, max_length=64)
    quantity_kg: float = Field(gt=0, le=100000)
    harvested_on: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    batch_id: str | None = None
    waste_kg: float = Field(0, ge=0, le=100000)

    @model_validator(mode="after")
    def _waste_is_part_of_the_harvest(self) -> "HarvestIn":
        """Waste is the part of what was picked that cannot be used, so never more than it."""
        if self.waste_kg > self.quantity_kg:
            raise ValueError("waste_kg cannot be more than quantity_kg")
        return self


class HarvestOut(HarvestIn):
    """A recorded harvest. `unsafe_until` is set when it was picked before a treatment's
    withholding period ended."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    harvested_on: datetime
    recorded_by: str | None
    unsafe_until: date | None = None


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
    # Recorded anyway, since it has been picked, but flagged so nobody sells it unknowingly.
    picked = ensure_utc(harvest.harvested_on)
    held = [w for w in active_withholding(db, site.id)
            if w.treated_at <= picked and w.safe_on > picked.date()]
    if held:
        audit.log(db, user.username, "harvest_in_withholding",
                  f"{site.name}: {body.crop_name} picked before {held[0].safe_on} "
                  f"({held[0].treatment})", site.id)
    db.commit()
    out = HarvestOut.model_validate(harvest)
    out.unsafe_until = held[0].safe_on if held else None
    return out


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
