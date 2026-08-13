"""Crop profiles: the built-in library plus each organisation's own.

Built-in profiles (no organisation) are readable by everyone and editable
by nobody through the API. Coordinators and admins manage their
organisation's own profiles.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import CropProfile, Parameter, Site, User
from ..schemas import CropCreate, CropProfileOut, ThresholdUpdate
from ..security import THRESHOLD_MANAGERS, current_user
from ..tenancy import visible_crops

router = APIRouter(prefix="/api/v1/crops", tags=["crops"])


@router.get("", response_model=list[CropProfileOut])
def list_crops(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Built-in crop profiles plus the organisation's own, the organisation's first, by name."""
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


def _own_crop_or_404(db: Session, crop_id: str, user: User) -> CropProfile:
    """Built-in and other tenants' profiles are not editable here: a 404 for
    other tenants (as everywhere), a 403 for built-ins, which the caller
    can see in the list and so would otherwise find a 404 confusing."""
    crop = db.get(CropProfile, crop_id)
    if crop is None or crop.organisation_id not in (None, user.organisation_id):
        raise HTTPException(404, "Crop profile not found")
    if crop.organisation_id is None:
        raise HTTPException(403, "Built-in crop profiles are read-only; create your own copy")
    return crop


@router.patch("/{crop_id}", response_model=CropProfileOut)
def update_crop(crop_id: str, body: ThresholdUpdate, db: Session = Depends(get_db),
                user: User = THRESHOLD_MANAGERS):
    """Edit an own profile's bands. This moves every site of the
    organisation that uses the profile (minus their per-site overrides),
    which is the point of a shared organisation profile."""
    crop = _own_crop_or_404(db, crop_id, user)
    changes = body.model_dump(exclude_none=True, exclude={"crop_name"})
    for param in Parameter:
        lo = changes.get(f"{param.value}_min", getattr(crop, f"{param.value}_min"))
        hi = changes.get(f"{param.value}_max", getattr(crop, f"{param.value}_max"))
        if lo > hi:
            raise HTTPException(422, f"{param.value}_min ({lo:g}) must not exceed "
                                     f"{param.value}_max ({hi:g})")
    for field, new in changes.items():
        old = getattr(crop, field)
        if old != new:
            setattr(crop, field, new)
            audit.log(db, user.username, "crop_changed",
                      f"{crop.crop_name}.{field}: {old:g} -> {new:g}",
                      organisation_id=user.organisation_id)
    db.commit()
    return crop


@router.delete("/{crop_id}", status_code=204)
def delete_crop(crop_id: str, db: Session = Depends(get_db), user: User = THRESHOLD_MANAGERS):
    """Delete one of the organisation's crop profiles. Refused with 409 while any site still
    grows it.
    """
    crop = _own_crop_or_404(db, crop_id, user)
    in_use = db.scalar(select(func.count(Site.id)).where(Site.crop_profile_id == crop.id))
    if in_use:
        raise HTTPException(409, f"{crop.crop_name} is used by {in_use} site(s); "
                                 "switch them to another crop first")
    db.delete(crop)
    audit.log(db, user.username, "crop_deleted", crop.crop_name,
              organisation_id=user.organisation_id)
    db.commit()
