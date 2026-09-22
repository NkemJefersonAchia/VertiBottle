"""Customer orders: who wants how much, by when."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, yields
from ..database import get_db
from ..models import Order, Sale, User, utcnow
from ..pagination import Page, paginate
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


@router.get("", response_model=list[OrderOut])
def list_orders(site_id: str, active: bool = False, page: Page = Depends(paginate(100)),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's orders, soonest due first. `active=true` lists only open ones."""
    get_site_or_404(db, site_id, user)
    q = select(Order).where(Order.site_id == site_id)
    if active:
        q = q.where(Order.status == "open")
    return db.scalars(page.apply(q.order_by(Order.due_on, Order.id))).all()


@router.post("", response_model=OrderOut, status_code=201)
def take_order(site_id: str, body: OrderIn, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Write down a customer's order."""
    site = get_site_or_404(db, site_id, user)
    order = Order(site_id=site.id, recorded_by=user.id, **body.model_dump())
    db.add(order)
    audit.log(db, user.username, "order_taken",
              f"{site.name}: {body.quantity_kg:g} kg {body.crop_name} for {body.buyer}", site.id)
    db.commit()
    return order


class ShortfallOut(BaseModel):
    """How far the growing crops fall short of an open order; null when it cannot be told."""
    order_id: str
    short_kg: float | None


@router.get("/shortfall", response_model=list[ShortfallOut])
def order_shortfall(site_id: str, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    """Whether the growing crops will cover each open order, soonest due first."""
    site = get_site_or_404(db, site_id, user)
    orders = db.scalars(select(Order).where(Order.site_id == site.id,
                                            Order.status == "open")).all()
    short = yields.shortfall(list(orders), yields.forecast(db, site))
    return [ShortfallOut(order_id=k, short_kg=v) for k, v in short.items()]


def _open_order(db: Session, site_id: str, order_id: str, user: User) -> Order:
    """An order still waiting: 404 if it is not at the site, 409 if it is already closed."""
    get_site_or_404(db, site_id, user)
    order = db.get(Order, order_id)
    if order is None or order.site_id != site_id:
        raise HTTPException(404, "Order not found")
    if order.status != "open":
        raise HTTPException(409, f"This order is already {order.status}")
    return order


class DeliveryIn(BaseModel):
    """What was really handed over, when it differs from the order."""
    quantity_kg: float | None = Field(None, gt=0, le=100_000)
    amount: int | None = Field(None, ge=0, le=10**9)


@router.post("/{order_id}/deliver", response_model=OrderOut)
def deliver_order(site_id: str, order_id: str, body: DeliveryIn | None = None,
                  db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The customer has the produce. Records the sale, so do not log it again."""
    order = _open_order(db, site_id, order_id, user)
    for field, value in (body.model_dump(exclude_none=True) if body else {}).items():
        setattr(order, field, value)
    order.status, order.closed_at = "delivered", utcnow()
    audit.log(db, user.username, "order_delivered",
              f"{order.quantity_kg:g} kg {order.crop_name} to {order.buyer} "
              f"for {order.amount} XAF", site_id)
    db.add(Sale(site_id=site_id, recorded_by=user.id, buyer=order.buyer,
                crop_name=order.crop_name, quantity_kg=order.quantity_kg, amount=order.amount))
    db.commit()
    return order


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(site_id: str, order_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """The customer no longer wants it, or it cannot be filled. No sale is recorded."""
    order = _open_order(db, site_id, order_id, user)
    order.status, order.closed_at = "cancelled", utcnow()
    audit.log(db, user.username, "order_cancelled",
              f"{order.quantity_kg:g} kg {order.crop_name} for {order.buyer}", site_id)
    db.commit()
    return order
