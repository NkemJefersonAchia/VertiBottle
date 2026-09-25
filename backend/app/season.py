"""Season report: how each crop did at a site, from seed to sale."""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Harvest, Sale, Site
from .yields import crop_key


@dataclass
class CropSeason:
    """One crop's figures over the period. Names are grouped without case or outer spaces."""
    crop_name: str
    harvested_kg: float = 0
    sold_kg: float = 0
    revenue: int = 0
    price_per_kg: float | None = None
    names: set[str] = field(default_factory=set, repr=False)


def crop_seasons(db: Session, site: Site, since: datetime) -> list[CropSeason]:
    """Every crop with activity at the site since a date, largest harvest first."""
    crops: dict[str, CropSeason] = {}

    def row(name: str) -> CropSeason:
        key = crop_key(name)
        crops.setdefault(key, CropSeason(crop_name=key)).names.add(name)
        return crops[key]

    for name, kg in db.execute(select(Harvest.crop_name, Harvest.quantity_kg).where(
            Harvest.site_id == site.id, Harvest.harvested_on >= since)):
        row(name).harvested_kg += kg
    for name, kg, amount in db.execute(select(Sale.crop_name, Sale.quantity_kg, Sale.amount)
                                       .where(Sale.site_id == site.id, Sale.sold_on >= since)):
        c = row(name)
        c.sold_kg += kg
        c.revenue += amount
    for c in crops.values():
        c.harvested_kg, c.sold_kg = round(c.harvested_kg, 2), round(c.sold_kg, 2)
        c.price_per_kg = round(c.revenue / c.sold_kg, 1) if c.sold_kg else None
    return sorted(crops.values(), key=lambda c: (-c.harvested_kg, c.crop_name))
