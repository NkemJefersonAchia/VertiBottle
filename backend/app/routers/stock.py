"""Site inventory: supplies on hand and when to reorder."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import StockItem, User
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/stock", tags=["stock"])

Unit = Literal["ml", "l", "g", "kg", "pcs"]


class StockIn(BaseModel):
    """A supply to keep track of and when to reorder it."""
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["nutrient", "seed", "other"] = "nutrient"
    unit: Unit = "ml"
    quantity: float = Field(0, ge=0)
    reorder_level: float = Field(0, ge=0)


class StockAdjust(BaseModel):
    """Positive to restock, negative to take some out."""
    delta: float = Field(allow_inf_nan=False)
    reason: str | None = Field(None, max_length=200)


class StockOut(StockIn):
    """A stock item and whether it is running low."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    low: bool


def _item(db: Session, site_id: str, item_id: str) -> StockItem:
    """A stock item at this site, or 404."""
    item = db.get(StockItem, item_id)
    if item is None or item.site_id != site_id:
        raise HTTPException(404, "Stock item not found")
    return item


@router.get("", response_model=list[StockOut])
def list_stock(site_id: str, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """The site's supplies, by name, with whether each is low."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(StockItem).where(StockItem.site_id == site_id)
                      .order_by(StockItem.name)).all()


@router.post("", response_model=StockOut, status_code=201)
def add_stock_item(site_id: str, body: StockIn, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    """Start tracking a supply. Names are unique per site (409 otherwise)."""
    site = get_site_or_404(db, site_id, user)
    item = StockItem(site_id=site.id, **body.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An item with that name already exists at this site") from None
    return item


@router.post("/{item_id}/adjust", response_model=StockOut)
def adjust_stock(site_id: str, item_id: str, body: StockAdjust,
                 db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Add (restock) or remove (use) a quantity. Refuses to go below zero."""
    site = get_site_or_404(db, site_id, user)
    item = _item(db, site_id, item_id)
    if item.quantity + body.delta < 0:
        raise HTTPException(400, f"Only {item.quantity:g} {item.unit} in stock")
    item.quantity = round(item.quantity + body.delta, 4)
    if not item.low:
        item.low_flagged_at = None
    audit.log(db, user.username, "stock_adjusted",
              f"{site.name}: {item.name} {body.delta:+g} {item.unit}"
              + (f" ({body.reason})" if body.reason else ""), site.id)
    db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def delete_stock_item(site_id: str, item_id: str, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    """Stop tracking a supply."""
    get_site_or_404(db, site_id, user)
    db.delete(_item(db, site_id, item_id))
    db.commit()
