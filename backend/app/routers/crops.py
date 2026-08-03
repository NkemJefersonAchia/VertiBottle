"""Crop profiles: the built-in library plus each organisation's own.

Built-in profiles (no organisation) are readable by everyone and editable
by nobody through the API. Coordinators and admins manage their
organisation's own profiles.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CropProfile, User
from ..schemas import CropProfileOut
from ..security import current_user
from ..tenancy import visible_crops

router = APIRouter(prefix="/api/v1/crops", tags=["crops"])


@router.get("", response_model=list[CropProfileOut])
def list_crops(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = visible_crops(user).order_by(CropProfile.organisation_id.is_(None),
                                     CropProfile.crop_name)
    return db.scalars(q).all()
