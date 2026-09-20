"""Seedling nursery: trays sown, seeds that came up, and seedlings planted out."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import SeedTray, User, utcnow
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
    transplanted: int
    seedlings_left: int
    closed_at: datetime | None
    notes: str | None


@router.get("", response_model=list[TrayOut])
def list_trays(site_id: str, page: Page = Depends(paginate(100)),
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's trays, most recently sown first."""
    get_site_or_404(db, site_id, user)
    q = select(SeedTray).where(SeedTray.site_id == site_id)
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
