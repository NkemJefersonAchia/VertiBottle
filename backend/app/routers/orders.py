"""Customer orders: who wants how much, by when."""

from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Order, User
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/orders", tags=["orders"])


class OrderIn(BaseModel):
    """What a customer asked for. `amount` is the agreed price of the whole order in XAF."""
    buyer: str = Field(min_length=1, max_length=120)
    crop_name: str = Field(min_length=1, max_length=64)
    quantity_kg: float = Field(gt=0, le=100_000)
    amount: int = Field(ge=0, le=10**9)
    due_on: date
    notes: str | None = Field(None, max_length=500)


class OrderOut(OrderIn):
    """An order and where it stands."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    status: str
    overdue: bool
    closed_at: datetime | None
    created_at: datetime


@router.post("", response_model=OrderOut, status_code=201)
def take_order(site_id: str, body: OrderIn, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Write down a customer's order."""
    site = get_site_or_404(db, site_id, user)
    order = Order(site_id=site.id, recorded_by=user.id, **body.model_dump())
    db.add(order)
    db.commit()
    return order
