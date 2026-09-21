"""Expected yields, from what finished batches actually gave."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Batch, Harvest, PlantLoss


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
