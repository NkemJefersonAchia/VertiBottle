"""Expected yields, from what finished batches actually gave."""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Batch, Harvest, Order, PlantLoss, SeedTray, Site


def crop_key(name: str) -> str:
    """Crop names are typed by hand, so compare them without case or outer spaces."""
    return name.strip().lower()


def grams_per_plant(db: Session, site_ids: list[str]) -> dict[str, float]:
    """Average grams per surviving plant for each crop, over harvested batches at these sites.

    Batches with no harvest linked to them are left out: nobody weighed them, which is not
    the same as a yield of nothing. Waste is taken off, since orders need usable produce.
    """
    kg = (select(Harvest.batch_id,
                 func.sum(Harvest.quantity_kg - Harvest.waste_kg).label("kg"))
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


def network_ids(db: Session, site: Site) -> list[str]:
    """Every site in the site's organisation, itself included."""
    return list(db.scalars(select(Site.id).where(Site.organisation_id == site.organisation_id)))


def usual_grams(db: Session, site: Site) -> dict[str, float]:
    """Grams per plant by crop: the site's own figure, or the organisation's if it has none."""
    return grams_per_plant(db, network_ids(db, site)) | grams_per_plant(db, [site.id])


def germination_rates(db: Session, site: Site) -> dict[str, float]:
    """Share of seeds that come up, by crop, from counted trays: the site's, else the network's."""
    def rates(site_ids: list[str]) -> dict[str, float]:
        totals: dict[str, tuple[int, int]] = {}
        for crop, seeds, up in db.execute(
                select(SeedTray.crop_name, SeedTray.seeds, SeedTray.germinated)
                .where(SeedTray.site_id.in_(site_ids), SeedTray.germinated.is_not(None))):
            sown, came_up = totals.get(crop_key(crop), (0, 0))
            totals[crop_key(crop)] = (sown + seeds, came_up + up)
        return {crop: up / sown for crop, (sown, up) in totals.items() if sown}
    return rates(network_ids(db, site)) | rates([site.id])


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
    usual = usual_grams(db, site)
    batches = db.scalars(select(Batch).where(Batch.site_id == site.id,
                                             Batch.status == "growing")).all()
    out = []
    for b in batches:
        alive = b.plants - (db.scalar(select(func.sum(PlantLoss.plants))
                                      .where(PlantLoss.batch_id == b.id)) or 0)
        grams = usual.get(crop_key(b.crop_name))
        picked = db.scalar(select(func.sum(Harvest.quantity_kg - Harvest.waste_kg))
                           .where(Harvest.batch_id == b.id)) or 0
        out.append(Forecast(
            batch_id=b.id, crop_name=b.crop_name, expected_on=b.expected_harvest,
            plants_alive=alive, grams_per_plant=None if grams is None else round(grams, 1),
            expected_kg=None if grams is None else round(max(alive * grams / 1000 - picked, 0), 2)))
    return sorted(out, key=lambda f: f.expected_on)


def shortfall(orders: list[Order], crops: list[Forecast]) -> dict[str, float | None]:
    """How many kg short the growing crops will be for each order, by order id.

    Orders are filled in the order they are due, so an earlier order can use up the crop a
    later one needed. Only batches due by the order's date count. None means a batch that
    counts has no known yield. Produce already picked is not counted: the farm log does not
    say how much of it is still there.
    """
    promised: dict[str, float] = {}
    short: dict[str, float | None] = {}
    for order in sorted(orders, key=lambda o: (o.due_on, o.id)):
        crop = crop_key(order.crop_name)
        promised[crop] = promised.get(crop, 0) + order.quantity_kg
        coming = _coming(crops, crop, order.due_on)
        short[order.id] = None if coming is None else round(
            min(max(promised[crop] - coming, 0), order.quantity_kg), 2)
    return short


def _coming(crops: list[Forecast], crop: str, by: date) -> float | None:
    """Kilograms of a crop expected by a date, or None if a batch's yield is unknown."""
    kg = [f.expected_kg for f in crops
          if crop_key(f.crop_name) == crop and f.expected_on.date() <= by]
    return None if None in kg else sum(kg)
