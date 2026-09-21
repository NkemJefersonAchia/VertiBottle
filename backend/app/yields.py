"""Expected yields, from what finished batches actually gave."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Batch, Harvest, PlantLoss, Site


def crop_key(name: str) -> str:
    """Crop names are typed by hand, so compare them without case or outer spaces."""
    return name.strip().lower()


def grams_per_plant(db: Session, site_ids: list[str]) -> dict[str, float]:
    """Average grams per surviving plant for each crop, over harvested batches at these sites.

    Batches with no harvest linked to them are left out: nobody weighed them, which is not
    the same as a yield of nothing.
    """
    kg = (select(Harvest.batch_id, func.sum(Harvest.quantity_kg).label("kg"))
          .group_by(Harvest.batch_id).subquery())
    lost = (select(PlantLoss.batch_id, func.sum(PlantLoss.plants).label("lost"))
            .group_by(PlantLoss.batch_id).subquery())
    rows = db.execute(
        select(Batch.crop_name, Batch.plants, kg.c.kg, lost.c.lost)
        .join(kg, kg.c.batch_id == Batch.id).outerjoin(lost, lost.c.batch_id == Batch.id)
        .where(Batch.site_id.in_(site_ids), Batch.status == "harvested")).all()
    totals: dict[str, tuple[float, int]] = {}
    for crop, plants, weight, dead in rows:
        grams, alive = totals.get(crop_key(crop), (0.0, 0))
        totals[crop_key(crop)] = (grams + weight * 1000, alive + plants - (dead or 0))
    return {crop: grams / alive for crop, (grams, alive) in totals.items() if alive}


@dataclass
class Forecast:
    """What a growing batch should still give, and when."""
    batch_id: str
    crop_name: str
    expected_on: datetime
    plants_alive: int
    grams_per_plant: float | None  # None when no batch of this crop has been weighed yet
    expected_kg: float | None


def forecast(db: Session, site: Site) -> list[Forecast]:
    """The site's growing batches, soonest harvest first, at the crop's usual yield.

    The yield comes from this site when it has grown the crop before, otherwise from the
    organisation's other sites.
    """
    network = db.scalars(select(Site.id).where(
        Site.organisation_id == site.organisation_id)).all()
    usual = grams_per_plant(db, list(network)) | grams_per_plant(db, [site.id])
    batches = db.scalars(select(Batch).where(Batch.site_id == site.id,
                                             Batch.status == "growing")).all()
    out = []
    for b in batches:
        alive = b.plants - (db.scalar(select(func.sum(PlantLoss.plants))
                                      .where(PlantLoss.batch_id == b.id)) or 0)
        grams = usual.get(crop_key(b.crop_name))
        picked = db.scalar(select(func.sum(Harvest.quantity_kg))
                           .where(Harvest.batch_id == b.id)) or 0
        out.append(Forecast(
            batch_id=b.id, crop_name=b.crop_name, expected_on=b.expected_harvest,
            plants_alive=alive, grams_per_plant=None if grams is None else round(grams, 1),
            expected_kg=None if grams is None else round(max(alive * grams / 1000 - picked, 0), 2)))
    return sorted(out, key=lambda f: f.expected_on)
