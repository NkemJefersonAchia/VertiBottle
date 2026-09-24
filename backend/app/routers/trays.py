"""Seedling nursery: trays sown, seeds that came up, and seedlings planted out."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, planner
from ..database import get_db
from ..models import Batch, SeedTray, User, utcnow
from ..pagination import Page, paginate
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/trays", tags=["nursery"])


class TrayIn(BaseModel):
    """A tray of seeds."""
    crop_name: str = Field(min_length=1, max_length=64)
    seeds: int = Field(ge=1, le=100_000)
    days_to_transplant: int = Field(14, ge=1, le=180)
    notes: str | None = Field(None, max_length=500)
    # Sent when the entry was made offline and uploaded later.
    sown_on: AwareDatetime | None = None

    @field_validator("sown_on")
    @classmethod
    def _not_in_the_future(cls, value: datetime | None) -> datetime | None:
        """Allow a little clock drift on the phone, but no more."""
        if value is not None and value > utcnow() + timedelta(minutes=5):
            raise ValueError("sown_on is in the future")
        return value


class TrayOut(BaseModel):
    """A tray and how its seedlings are doing."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    crop_name: str
    seeds: int
    sown_on: datetime
    ready_on: datetime
    germinated: int | None
    germination_percent: float | None
    transplanted: int
    seedlings_left: int
    closed_at: datetime | None
    notes: str | None


@router.get("", response_model=list[TrayOut])
def list_trays(site_id: str, active: bool = False, page: Page = Depends(paginate(100)),
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's trays, most recently sown first. `active=true` leaves out closed ones."""
    get_site_or_404(db, site_id, user)
    q = select(SeedTray).where(SeedTray.site_id == site_id)
    if active:
        q = q.where(SeedTray.closed_at.is_(None))
    return db.scalars(page.apply(q.order_by(SeedTray.sown_on.desc(), SeedTray.id))).all()


@router.post("", response_model=TrayOut, status_code=201)
def sow_tray(site_id: str, body: TrayIn, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    """Record a tray of seeds sown in the nursery."""
    site = get_site_or_404(db, site_id, user)
    tray = SeedTray(site_id=site.id, sown_by=user.id, **body.model_dump(exclude_none=True))
    db.add(tray)
    audit.log(db, user.username, "tray_sown", f"{site.name}: {body.seeds} {body.crop_name}",
              site.id)
    db.commit()
    return tray


class CropGermination(BaseModel):
    """How well one crop's seeds come up at the site."""
    crop_name: str
    trays: int
    seeds: int
    germinated: int
    germination_percent: float


@router.get("/germination", response_model=list[CropGermination])
def germination_by_crop(site_id: str, db: Session = Depends(get_db),
                        user: User = Depends(current_user)):
    """Germination per crop over every counted tray, worst first, to spot bad seed."""
    get_site_or_404(db, site_id, user)
    rows = db.execute(
        select(SeedTray.crop_name, func.count(SeedTray.id), func.sum(SeedTray.seeds),
               func.sum(SeedTray.germinated))
        .where(SeedTray.site_id == site_id, SeedTray.germinated.is_not(None))
        .group_by(SeedTray.crop_name)).all()
    out = [CropGermination(crop_name=crop, trays=trays, seeds=seeds, germinated=up,
                           germination_percent=round(up * 100 / seeds, 1))
           for crop, trays, seeds, up in rows]
    return sorted(out, key=lambda c: (c.germination_percent, c.crop_name))


class SowingOut(BaseModel):
    """Seeds to sow for an open order. `plants` and `seeds` are null when the yield is unknown."""
    model_config = ConfigDict(from_attributes=True)
    order_id: str
    buyer: str
    crop_name: str
    short_kg: float
    plants: int | None
    seeds: int | None
    sow_by: date
    days_to_transplant: int
    late: bool


@router.get("/plan", response_model=list[SowingOut])
def sowing_plan(site_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """What to sow, how much and by when, to fill the orders the growing crops will not."""
    return planner.sowing_plan(db, get_site_or_404(db, site_id, user))


class GerminationIn(BaseModel):
    """How many seeds have come up."""
    germinated: int = Field(ge=0, le=100_000)


def _open_tray(db: Session, site_id: str, tray_id: str, user: User) -> SeedTray:
    """A tray still in the nursery: 404 if it is not at the site, 409 if it is closed."""
    get_site_or_404(db, site_id, user)
    tray = db.get(SeedTray, tray_id)
    if tray is None or tray.site_id != site_id:
        raise HTTPException(404, "Tray not found")
    if tray.closed_at is not None:
        raise HTTPException(409, "This tray is closed")
    return tray


@router.post("/{tray_id}/germination", response_model=TrayOut)
def count_germination(site_id: str, tray_id: str, body: GerminationIn,
                      db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Record how many seeds came up. Counting again replaces the last count."""
    tray = _open_tray(db, site_id, tray_id, user)
    if body.germinated > tray.seeds:
        raise HTTPException(409, f"Only {tray.seeds} seeds were sown in this tray")
    if body.germinated < tray.transplanted:
        raise HTTPException(409, f"{tray.transplanted} seedlings were already planted out")
    tray.germinated = body.germinated
    audit.log(db, user.username, "tray_counted",
              f"{tray.crop_name}: {body.germinated} of {tray.seeds} came up", site_id)
    db.commit()
    return tray


class TransplantIn(BaseModel):
    """Seedlings to move from the tray to the bottles."""
    plants: int = Field(ge=1, le=100_000)
    days_to_harvest: int = Field(45, ge=1, le=730)


class TransplantOut(BaseModel):
    """The tray after planting out, and the batch it started."""
    tray: TrayOut
    batch_id: str


@router.post("/{tray_id}/transplant", response_model=TransplantOut, status_code=201)
def transplant(site_id: str, tray_id: str, body: TransplantIn, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Plant seedlings out. They start a new batch, so losses and harvests follow from here."""
    tray = _open_tray(db, site_id, tray_id, user)
    if tray.germinated is None:
        raise HTTPException(409, "Count the seedlings in this tray first")
    if body.plants > tray.seedlings_left:
        raise HTTPException(409, f"Only {tray.seedlings_left} seedlings are left in this tray")
    batch = Batch(site_id=site_id, crop_name=tray.crop_name, **body.model_dump())
    db.add(batch)
    audit.log(db, user.username, "tray_transplanted",
              f"{tray.crop_name}: {body.plants} planted out", site_id)
    tray.transplanted += body.plants
    if tray.seedlings_left == 0:
        tray.closed_at = utcnow()
    db.commit()
    return {"tray": tray, "batch_id": batch.id}


@router.post("/{tray_id}/discard", response_model=TrayOut)
def discard_tray(site_id: str, tray_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Close a tray that failed or is no longer needed. Its counts are kept."""
    tray = _open_tray(db, site_id, tray_id, user)
    audit.log(db, user.username, "tray_discarded",
              f"{tray.crop_name}: {tray.seedlings_left} seedlings left", site_id)
    tray.closed_at = utcnow()
    db.commit()
    return tray
