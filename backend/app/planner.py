"""Sowing plan: what to sow, how much and by when, so that open orders can be filled."""

import math
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import yields
from .models import Batch, Order, SeedTray, Site, utcnow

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
    late: bool


def _days(db: Session, site: Site, model: type[Batch] | type[SeedTray], column, crop: str,
          default: int) -> int:
    """The days set on the latest batch or tray of the crop at the site, else the default."""
    rows = db.execute(select(model.crop_name, column).where(model.site_id == site.id)
                      .order_by(model.id)).all()
    latest = [days for name, days in rows if yields.crop_key(name) == crop]
    return latest[-1] if latest else default


def _in_nursery(db: Session, site: Site, germination: dict[str, float]) -> list[list]:
    """[crop, day ready to plant out, seedlings] for each open tray, soonest ready first.
    Uncounted trays are expected to germinate at the crop's usual rate, or fully when that is
    unknown."""
    out = []
    for tray in db.scalars(select(SeedTray).where(SeedTray.site_id == site.id,
                                                  SeedTray.closed_at.is_(None))):
        crop = yields.crop_key(tray.crop_name)
        coming = (tray.seedlings_left if tray.germinated is not None
                  else int(tray.seeds * germination.get(crop, 1)))
        out.append([crop, tray.ready_on.date(), coming])
    return sorted(out, key=lambda t: t[1])


def _take(nursery: list[list], crop: str, ready_by: date, wanted: int) -> int:
    """Take up to `wanted` seedlings of a crop from trays ready to plant out by a day."""
    taken = 0
    for tray in nursery:
        if tray[0] == crop and tray[1] <= ready_by and taken < wanted:
            used = min(tray[2], wanted - taken)
            tray[2] -= used
            taken += used
    return taken


def sowing_plan(db: Session, site: Site) -> list[Sowing]:
    """One sowing per open order the growing crops fall short of, earliest sowing first.

    Seedlings already in the nursery go to the soonest orders they can still be grown for.
    """
    orders = list(db.scalars(select(Order).where(Order.site_id == site.id,
                                                 Order.status == "open")))
    short = yields.shortfall(orders, yields.forecast(db, site))
    grams = yields.usual_grams(db, site)
    germination = yields.germination_rates(db, site)
    nursery = _in_nursery(db, site, germination)
    plan = []
    for order in sorted(orders, key=lambda o: (o.due_on, o.id)):
        kg = short.get(order.id)
        if not kg:  # covered, or no way to tell
            continue
        crop = yields.crop_key(order.crop_name)
        g = grams.get(crop)
        plants = math.ceil(kg * 1000 / g) if g else None
        grow = _days(db, site, Batch, Batch.days_to_harvest, crop, DEFAULT_DAYS_TO_HARVEST)
        if plants is not None:
            plants -= _take(nursery, crop, order.due_on - timedelta(days=grow), plants)
            if not plants:
                continue
        rate = germination.get(yields.crop_key(order.crop_name))
        seeds = None if plants is None else math.ceil(plants / rate) if rate else plants
        in_tray = _days(db, site, SeedTray, SeedTray.days_to_transplant, crop,
                        DEFAULT_DAYS_TO_TRANSPLANT)
        sow_by = order.due_on - timedelta(days=grow + in_tray)
        plan.append(Sowing(order_id=order.id, buyer=order.buyer, crop_name=order.crop_name,
                           short_kg=kg, plants=plants, seeds=seeds, sow_by=sow_by,
                           days_to_transplant=in_tray,
                           late=sow_by < utcnow().date()))
    return sorted(plan, key=lambda p: (p.sow_by, p.order_id))
