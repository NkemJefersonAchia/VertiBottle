"""Water log: reservoir top-ups and water use per kilogram harvested."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Harvest, User, WaterTopUp, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/water", tags=["water"])


class TopUpIn(BaseModel):
    """Water added to the reservoir."""
    litres: float = Field(gt=0, le=100000)
    topped_on: datetime | None = None


class TopUpOut(BaseModel):
    """A recorded top-up."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    litres: float
    topped_on: datetime


@router.get("", response_model=list[TopUpOut])
def list_topups(site_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """The last 100 reservoir top-ups, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(WaterTopUp).where(WaterTopUp.site_id == site_id)
                      .order_by(WaterTopUp.topped_on.desc()).limit(100)).all()


@router.post("", response_model=TopUpOut, status_code=201)
def record_topup(site_id: str, body: TopUpIn, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Log water added to the reservoir; the time defaults to now."""
    site = get_site_or_404(db, site_id, user)
    row = WaterTopUp(site_id=site.id, litres=body.litres, recorded_by=user.id,
                     topped_on=body.topped_on or utcnow())
    db.add(row)
    audit.log(db, user.username, "water_topped_up", f"{site.name}: {body.litres:g} L", site.id)
    db.commit()
    return row


@router.delete("/{topup_id}", status_code=204)
def delete_topup(site_id: str, topup_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Remove a top-up logged by mistake."""
    get_site_or_404(db, site_id, user)
    row = db.get(WaterTopUp, topup_id)
    if row is None or row.site_id != site_id:
        raise HTTPException(404, "Top-up not found")
    db.delete(row)
    db.commit()


@router.get("/summary")
def water_summary(site_id: str, days: int = 30, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Litres added and kilograms harvested over the window, and their ratio."""
    get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(days=max(1, min(days, 365)))
    litres = db.scalar(select(func.coalesce(func.sum(WaterTopUp.litres), 0)).where(
        WaterTopUp.site_id == site_id, WaterTopUp.topped_on >= since))
    kg = db.scalar(select(func.coalesce(func.sum(Harvest.quantity_kg), 0)).where(
        Harvest.site_id == site_id, Harvest.harvested_on >= since))
    return {"days": days, "litres": round(litres, 1), "harvested_kg": round(kg, 2),
            "litres_per_kg": round(litres / kg, 1) if kg else None}
