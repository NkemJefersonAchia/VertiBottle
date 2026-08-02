"""Organisation scoping helpers.

Every read and write goes through these, so a user only ever sees sites,
alerts, readings, notifications and users of their own organisation. A
resource in another organisation is reported as 404, exactly like a
missing one, so ids from other tenants cannot be probed.
"""

from fastapi import HTTPException
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .models import Site, User


def org_site_ids(user: User) -> Select:
    """Subquery of the ids of every site in the user's organisation."""
    return select(Site.id).where(Site.organisation_id == user.organisation_id)


def get_site_or_404(db: Session, site_id: str, user: User) -> Site:
    site = db.get(Site, site_id)
    if site is None or site.organisation_id != user.organisation_id:
        raise HTTPException(404, "Site not found")
    return site


def same_org(user: User, other: User) -> bool:
    return user.organisation_id == other.organisation_id
