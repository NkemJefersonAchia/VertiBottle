"""Season report: how each crop did at a site, from seed to sale."""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Batch, Harvest, Order, PlantLoss, Sale, SeedTray, Site, ensure_utc
from .yields import crop_key


@dataclass
class CropSeason:
    """One crop's figures over the period. Names are grouped without case or outer spaces,
    and shown as typed, preferring a capitalised spelling.

    `grams_per_plant` divides everything harvested in the period by the plants of batches
    planted in it, so early in a season, with old batches still being picked, it runs high.
    """
    crop_name: str
    seeds: int = 0
    germinated: int = 0
    seeds_counted: int = 0
    plants: int = 0
    plants_lost: int = 0
    harvested_kg: float = 0
    waste_kg: float = 0
    sold_kg: float = 0
    revenue: int = 0
    price_per_kg: float | None = None
    waste_percent: float | None = None
    survival_percent: float | None = None
    germination_percent: float | None = None
    grams_per_plant: float | None = None
    names: set[str] = field(default_factory=set, repr=False)


def crop_seasons(db: Session, site: Site, since: datetime) -> list[CropSeason]:
    """Every crop with activity at the site since a date, largest harvest first."""
    crops: dict[str, CropSeason] = {}

    def row(name: str) -> CropSeason:
        key = crop_key(name)
        crops.setdefault(key, CropSeason(crop_name=key)).names.add(name)
        return crops[key]

    for name, seeds, up in db.execute(select(SeedTray.crop_name, SeedTray.seeds,
                                             SeedTray.germinated).where(
            SeedTray.site_id == site.id, SeedTray.sown_on >= since)):
        c = row(name)
        c.seeds += seeds
        if up is not None:
            c.seeds_counted += seeds
            c.germinated += up
    for name, plants, lost in db.execute(
            select(Batch.crop_name, Batch.plants,
                   select(func.coalesce(func.sum(PlantLoss.plants), 0))
                   .where(PlantLoss.batch_id == Batch.id).scalar_subquery())
            .where(Batch.site_id == site.id, Batch.planted_on >= since)):
        c = row(name)
        c.plants += plants
        c.plants_lost += lost
    for name, kg, waste in db.execute(
            select(Harvest.crop_name, Harvest.quantity_kg, Harvest.waste_kg).where(
                Harvest.site_id == site.id, Harvest.harvested_on >= since)):
        c = row(name)
        c.harvested_kg += kg
        c.waste_kg += waste or 0
    for name, kg, amount in db.execute(select(Sale.crop_name, Sale.quantity_kg, Sale.amount)
                                       .where(Sale.site_id == site.id, Sale.sold_on >= since)):
        c = row(name)
        c.sold_kg += kg
        c.revenue += amount
    for c in crops.values():
        c.crop_name = sorted(c.names, key=lambda n: (n != n.strip(), n.islower(), n))[0].strip()
        c.harvested_kg, c.sold_kg = round(c.harvested_kg, 2), round(c.sold_kg, 2)
        c.germination_percent = (round(c.germinated * 100 / c.seeds_counted, 1)
                                 if c.seeds_counted else None)
        c.survival_percent = (round((c.plants - c.plants_lost) * 100 / c.plants, 1)
                              if c.plants else None)
        alive = c.plants - c.plants_lost
        c.grams_per_plant = round(c.harvested_kg * 1000 / alive, 1) if alive else None
        c.waste_kg = round(c.waste_kg, 2)
        c.waste_percent = round(c.waste_kg * 100 / c.harvested_kg, 1) if c.harvested_kg else None
        c.price_per_kg = round(c.revenue / c.sold_kg, 1) if c.sold_kg else None
    return sorted(crops.values(), key=lambda c: (-c.harvested_kg, c.crop_name.lower()))


@dataclass
class Buyer:
    """What one customer has bought. Names are grouped without case or outer spaces."""
    name: str
    sales: int = 0
    kg: float = 0
    spent: int = 0
    last_bought: datetime | None = None
    open_orders: int = 0
    open_kg: float = 0


def buyers(db: Session, site: Site, since: datetime) -> list[Buyer]:
    """Customers who bought from the site since a date, or have an open order, biggest spender
    first. Sales with no buyer written down are left out."""
    out: dict[str, Buyer] = {}
    for name, kg, amount, sold_on in db.execute(
            select(Sale.buyer, Sale.quantity_kg, Sale.amount, Sale.sold_on)
            .where(Sale.site_id == site.id, Sale.sold_on >= since, Sale.buyer.is_not(None))):
        if not name.strip():
            continue
        b = out.setdefault(crop_key(name), Buyer(name=name.strip()))
        b.sales += 1
        b.kg += kg
        b.spent += amount
        sold_on = ensure_utc(sold_on)
        b.last_bought = max(b.last_bought or sold_on, sold_on)
    for name, kg in db.execute(select(Order.buyer, Order.quantity_kg)
                               .where(Order.site_id == site.id, Order.status == "open")):
        b = out.setdefault(crop_key(name), Buyer(name=name.strip()))
        b.open_orders += 1
        b.open_kg += kg
    for b in out.values():
        b.kg, b.open_kg = round(b.kg, 2), round(b.open_kg, 2)
    return sorted(out.values(), key=lambda b: (-b.spent, b.name.lower()))
