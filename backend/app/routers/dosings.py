"""Nutrient dosing log: what was added to each reservoir and when."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Dosing, StockItem, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/dosings", tags=["dosings"])


class DosingIn(BaseModel):
    """A nutrient or pH dose added to the water."""
    product: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=100000)
    unit: Literal["ml", "l", "g", "kg"] = "ml"
    dosed_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)


class DosingOut(DosingIn):
    """A recorded dose."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    dosed_at: datetime
    recorded_by: str | None


# Unit conversions to the stock item's unit (same dimension only).
_FACTORS = {("l", "ml"): 1000, ("ml", "l"): 0.001, ("kg", "g"): 1000, ("g", "kg"): 0.001}


def _deduct_from_stock(db: Session, site_id: str, dosing: Dosing) -> None:
    """If the site stocks a product with this name, take the dose out of
    it. Unknown products and incompatible units are simply not tracked."""
    item = db.scalar(select(StockItem).where(StockItem.site_id == site_id,
                                             StockItem.name == dosing.product))
    if item is None:
        return
    factor = 1 if item.unit == dosing.unit else _FACTORS.get((dosing.unit, item.unit))
    if factor is None:
        return
    item.quantity = max(0.0, round(item.quantity - dosing.amount * factor, 4))


@router.get("", response_model=list[DosingOut])
def list_dosings(site_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Nutrient and pH doses given at the site, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Dosing).where(Dosing.site_id == site_id)
                      .order_by(Dosing.dosed_at.desc())).all()


@router.post("", response_model=DosingOut, status_code=201)
def record_dosing(site_id: str, body: DosingIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Log a dose. A stock item with the same name is reduced by the amount, converted to its
    unit.
    """
    site = get_site_or_404(db, site_id, user)
    dosing = Dosing(site_id=site.id, recorded_by=user.id,
                    **body.model_dump(exclude={"dosed_at"}),
                    dosed_at=body.dosed_at or utcnow())
    db.add(dosing)
    _deduct_from_stock(db, site.id, dosing)
    audit.log(db, user.username, "dosing_recorded",
              f"{site.name}: {body.amount:g} {body.unit} {body.product}", site.id)
    db.commit()
    return dosing


@router.delete("/{dosing_id}", status_code=204)
def delete_dosing(site_id: str, dosing_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Remove a dose logged by mistake. Stock is not given back automatically."""
    site = get_site_or_404(db, site_id, user)
    dosing = db.get(Dosing, dosing_id)
    if dosing is None or dosing.site_id != site.id:
        raise HTTPException(404, "Dosing not found")
    db.delete(dosing)
    db.commit()
