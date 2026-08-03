"""Crop profiles: the built-in library plus each organisation's own.

Built-in profiles (no organisation) are readable by everyone and editable
by nobody through the API. Coordinators and admins manage their
organisation's own profiles.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import CropProfile, User
from ..schemas import CropCreate, CropProfileOut
from ..security import THRESHOLD_MANAGERS, current_user
from ..tenancy import visible_crops

router = APIRouter(prefix="/api/v1/crops", tags=["crops"])


@router.get("", response_model=list[CropProfileOut])
def list_crops(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = visible_crops(user).order_by(CropProfile.organisation_id.is_(None),
                                     CropProfile.crop_name)
    return db.scalars(q).all()


@router.post("", response_model=CropProfileOut, status_code=201)
def create_crop(body: CropCreate, db: Session = Depends(get_db),
                user: User = THRESHOLD_MANAGERS):
    """Add a crop profile private to the caller's organisation. A name may
    shadow a built-in one (say, a cooler-climate "lettuce"); the
    organisation's own then wins whenever that name is used."""
    clash = db.scalar(select(CropProfile.id).where(
        CropProfile.organisation_id == user.organisation_id,
        CropProfile.crop_name == body.crop_name))
    if clash:
        raise HTTPException(409, f"Your organisation already has a crop called {body.crop_name}")
    crop = CropProfile(organisation_id=user.organisation_id, **body.model_dump())
    db.add(crop)
    audit.log(db, user.username, "crop_created", body.crop_name,
              organisation_id=user.organisation_id)
    db.commit()
    return crop
