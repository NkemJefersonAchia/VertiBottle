"""Sales, costs and profit per site (amounts in XAF)."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, season
from ..database import get_db
from ..models import Cost, Sale, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}", tags=["finance"])

Category = Literal["nutrients", "seeds", "equipment", "labour", "power", "other"]


class SaleIn(BaseModel):
    """Produce sold."""
    crop_name: str = Field(min_length=1, max_length=64)
    quantity_kg: float = Field(gt=0, le=100000)
    amount: int = Field(ge=0, le=10**9)
    buyer: str | None = Field(None, max_length=120)
    sold_on: datetime | None = None


class SaleOut(SaleIn):
    """A recorded sale."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    sold_on: datetime


class CostIn(BaseModel):
    """Money spent."""
    category: Category
    amount: int = Field(gt=0, le=10**9)
    note: str | None = Field(None, max_length=200)
    spent_on: datetime | None = None


class CostOut(CostIn):
    """A recorded cost."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    spent_on: datetime


class Profit(BaseModel):
    """Revenue, costs and profit over a period, broken down by crop and category."""
    days: int
    revenue: int
    costs: int
    profit: int
    revenue_by_crop: dict[str, int]
    costs_by_category: dict[str, int]
    price_per_kg: dict[str, float]


@router.get("/sales", response_model=list[SaleOut])
def list_sales(site_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Sales at the site, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Sale).where(Sale.site_id == site_id)
                      .order_by(Sale.sold_on.desc())).all()


@router.post("/sales", response_model=SaleOut, status_code=201)
def record_sale(site_id: str, body: SaleIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Log a sale in XAF; the date defaults to now."""
    site = get_site_or_404(db, site_id, user)
    sale = Sale(site_id=site.id, recorded_by=user.id, **body.model_dump(exclude={"sold_on"}),
                sold_on=body.sold_on or utcnow())
    db.add(sale)
    audit.log(db, user.username, "sale_recorded",
              f"{site.name}: {body.quantity_kg:g} kg {body.crop_name} for {body.amount} XAF",
              site.id)
    db.commit()
    return sale


class BuyerOut(BaseModel):
    """A customer: what they bought over the period and what they have on order."""
    model_config = ConfigDict(from_attributes=True)
    name: str
    sales: int
    kg: float
    spent: int
    last_bought: datetime | None
    open_orders: int
    open_kg: float


@router.get("/buyers", response_model=list[BuyerOut])
def list_buyers(site_id: str, days: int = Query(365, ge=1, le=3660),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's customers over the last `days` days, biggest spender first."""
    site = get_site_or_404(db, site_id, user)
    return season.buyers(db, site, utcnow() - timedelta(days=days))


@router.get("/costs", response_model=list[CostOut])
def list_costs(site_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Costs at the site, newest first."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Cost).where(Cost.site_id == site_id)
                      .order_by(Cost.spent_on.desc())).all()


@router.post("/costs", response_model=CostOut, status_code=201)
def record_cost(site_id: str, body: CostIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Log a cost in XAF under a category; the date defaults to now."""
    site = get_site_or_404(db, site_id, user)
    cost = Cost(site_id=site.id, recorded_by=user.id, **body.model_dump(exclude={"spent_on"}),
                spent_on=body.spent_on or utcnow())
    db.add(cost)
    audit.log(db, user.username, "cost_recorded",
              f"{site.name}: {body.amount} XAF {body.category}", site.id)
    db.commit()
    return cost


def _delete(db: Session, site_id: str, model: type[Sale] | type[Cost], entry_id: str) -> None:
    """Delete a sale or cost that belongs to this site, or 404."""
    entry = db.get(model, entry_id)
    if entry is None or entry.site_id != site_id:
        raise HTTPException(404, "Entry not found")
    db.delete(entry)
    db.commit()


@router.delete("/sales/{entry_id}", status_code=204)
def delete_sale(site_id: str, entry_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Remove a sale logged by mistake."""
    get_site_or_404(db, site_id, user)
    _delete(db, site_id, Sale, entry_id)


@router.delete("/costs/{entry_id}", status_code=204)
def delete_cost(site_id: str, entry_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Remove a cost logged by mistake."""
    get_site_or_404(db, site_id, user)
    _delete(db, site_id, Cost, entry_id)


@router.get("/profit", response_model=Profit)
def profit(site_id: str, days: int = Query(90, ge=1, le=3660), db: Session = Depends(get_db),
           user: User = Depends(current_user)):
    """Revenue by crop, costs by category, and profit over the last `days` days."""
    get_site_or_404(db, site_id, user)
    since = utcnow() - timedelta(days=days)
    sales = db.execute(select(Sale.crop_name, func.sum(Sale.amount), func.sum(Sale.quantity_kg))
                       .where(Sale.site_id == site_id, Sale.sold_on >= since)
                       .group_by(Sale.crop_name)).all()
    costs = dict(db.execute(select(Cost.category, func.sum(Cost.amount))
                            .where(Cost.site_id == site_id, Cost.spent_on >= since)
                            .group_by(Cost.category)).all())
    revenue_by_crop = {c: int(a) for c, a, _ in sales}
    revenue, spent = sum(revenue_by_crop.values()), int(sum(costs.values()))
    return Profit(days=days, revenue=revenue, costs=spent, profit=revenue - spent,
                  revenue_by_crop=revenue_by_crop,
                  costs_by_category={k: int(v) for k, v in costs.items()},
                  price_per_kg={c: round(a / kg, 1) for c, a, kg in sales if kg})
