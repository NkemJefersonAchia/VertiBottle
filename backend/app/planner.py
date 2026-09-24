"""Sowing plan: what to sow, how much and by when, so that open orders can be filled."""

import math
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import yields
from .models import Order, Site

DEFAULT_DAYS_TO_HARVEST = 45
DEFAULT_DAYS_TO_TRANSPLANT = 14


@dataclass
class Sowing:
    """Seeds to sow for one order. Plants and seeds are None when the crop's yield is unknown.

    Seeds allow for the crop's germination rate when trays of it have been counted; until then
    they equal the plants, and the grower should add their own spare.
    """
    order_id: str
    buyer: str
    crop_name: str
    short_kg: float
    plants: int | None
    seeds: int | None
    sow_by: date
    days_to_transplant: int


def sowing_plan(db: Session, site: Site) -> list[Sowing]:
    """One sowing per open order the growing crops fall short of, earliest sowing first."""
    orders = list(db.scalars(select(Order).where(Order.site_id == site.id,
                                                 Order.status == "open")))
    short = yields.shortfall(orders, yields.forecast(db, site))
    grams = yields.usual_grams(db, site)
    germination = yields.germination_rates(db, site)
    plan = []
    for order in orders:
        kg = short.get(order.id)
        if not kg:  # covered, or no way to tell
            continue
        g = grams.get(yields.crop_key(order.crop_name))
        plants = math.ceil(kg * 1000 / g) if g else None
        rate = germination.get(yields.crop_key(order.crop_name))
        seeds = None if plants is None else math.ceil(plants / rate) if rate else plants
        sow_by = order.due_on - timedelta(days=DEFAULT_DAYS_TO_HARVEST + DEFAULT_DAYS_TO_TRANSPLANT)
        plan.append(Sowing(order_id=order.id, buyer=order.buyer, crop_name=order.crop_name,
                           short_kg=kg, plants=plants, seeds=seeds, sow_by=sow_by,
                           days_to_transplant=DEFAULT_DAYS_TO_TRANSPLANT))
    return sorted(plan, key=lambda p: (p.sow_by, p.order_id))
