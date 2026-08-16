"""Organisation scoping helpers.

Every read and write goes through these, so a user only ever sees sites,
alerts, readings, notifications and users of their own organisation. A
resource in another organisation is reported as 404, exactly like a
missing one, so ids from other tenants cannot be probed.
"""

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from .models import CropProfile, Site, User


def org_site_ids(user: User) -> Select:
    """Subquery of the ids of every site in the user's organisation."""
    return select(Site.id).where(Site.organisation_id == user.organisation_id)


def get_site_or_404(db: Session, site_id: str, user: User) -> Site:
    """A site in the caller's organisation, or 404. Other organisations' sites look missing so
    ids cannot be probed.
    """
    site = db.get(Site, site_id)
    if site is None or site.organisation_id != user.organisation_id:
        raise HTTPException(404, "Site not found")
    return site


def same_org(user: User, other: User) -> bool:
    """True if both users belong to the same organisation."""
    return user.organisation_id == other.organisation_id


def visible_crops(user: User) -> Select:
    """Built-in crop profiles plus the user's organisation's own."""
    return select(CropProfile).where(or_(CropProfile.organisation_id.is_(None),
                                         CropProfile.organisation_id == user.organisation_id))


def find_crop(db: Session, crop_name: str, user: User) -> CropProfile | None:
    """Look a crop up by name the way a user means it: their organisation's
    own profile wins over a built-in one with the same name."""
    matches = db.scalars(visible_crops(user).where(CropProfile.crop_name == crop_name)).all()
    own = [c for c in matches if c.organisation_id is not None]
    return (own or matches or [None])[0]
