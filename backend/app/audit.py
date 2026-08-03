"""Append-only audit trail (FR 8.1).

Every reading, alert transition, notification dispatch, acknowledgement and
administrative action lands here. Write-only by design: there is no update
or delete path anywhere in the codebase, matching the SRS business rule
that audit entries are immutable even for administrators.
"""

from sqlalchemy.orm import Session

from .models import AuditLog, Site


def log(db: Session, actor: str, action: str, detail: str, site_id: str | None = None,
        *, organisation_id: str | None = None) -> None:
    """Append one entry. The organisation is taken from the site when one is
    given (a cheap identity-map hit: callers have the site loaded already);
    pass `organisation_id` for events that have no site, like logins."""
    if organisation_id is None and site_id is not None:
        site = db.get(Site, site_id)
        organisation_id = site.organisation_id if site else None
    db.add(AuditLog(actor=actor, action=action, detail=detail, site_id=site_id,
                    organisation_id=organisation_id))
