"""Site endpoints: overview cards, per-site detail, registration and
threshold management (FR 3, FR 7)."""

import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import audit
from ..config import settings
from ..database import get_db
from ..device_auth import issue_key, revoke_key
from ..models import (
    Alert,
    AlertState,
    Parameter,
    SensorNode,
    Site,
    SiteThreshold,
    User,
    utcnow,
)
from ..rule_engine import OPEN_STATES
from ..schemas import (
    CropProfileOut,
    NodeCreate,
    NodeKey,
    NodeOut,
    SiteBands,
    SiteCard,
    SiteCreate,
    SiteDetail,
    SiteUpdate,
    ThresholdUpdate,
    UserOut,
)
from ..security import ADMIN_ONLY, THRESHOLD_MANAGERS, current_user
from ..state_machine import retire
from ..tenancy import find_crop, get_site_or_404, org_site_ids

router = APIRouter(prefix="/api/v1", tags=["sites"])

# Dashboard traffic light: red = a confirmed alert needs attention,
# amber = something is being watched or was acknowledged but not yet
# resolved, green = all channels in band, offline = node gone quiet.
RED_STATES = {AlertState.alert_raised, AlertState.notification_sent}
AMBER_STATES = {AlertState.watch, AlertState.acknowledged}


def _site_status(site: Site, open_alerts: list[Alert]) -> tuple[str, bool]:
    """Traffic-light status and whether the node is online: offline when it has not reported
    recently, red while an alert is raised and unacknowledged, amber for a watch or an
    acknowledged alert, green otherwise.
    """
    last_seen = site.last_seen
    online = bool(
        last_seen
        and (utcnow() - last_seen) < timedelta(seconds=settings.NODE_OFFLINE_AFTER_SECONDS)
    )
    if not online:
        return "offline", False
    states = {a.state for a in open_alerts}
    if states & RED_STATES:
        return "red", True
    if states & AMBER_STATES:
        return "amber", True
    return "green", True


def site_bands(site: Site) -> SiteBands:
    """The bands the rule engine actually uses for this site."""
    values: dict = {"crop_name": site.crop_profile.crop_name,
                    "overridden": sorted(o.parameter.value for o in site.threshold_overrides)}
    for param in Parameter:
        values[f"{param.value}_min"], values[f"{param.value}_max"] = site.band(param)
    return SiteBands(**values)


def _card(site: Site, open_alerts: list[Alert]) -> SiteCard:
    """One overview card for the site, from its open alerts."""
    status, online = _site_status(site, open_alerts)
    return SiteCard(
        id=site.id,
        name=site.name,
        site_type=site.site_type,
        location=site.location,
        crop_name=site.crop_profile.crop_name,
        status=status if site.active else "inactive",
        active_alerts=len(open_alerts),
        last_updated=site.last_seen,
        node_online=online,
        active=site.active,
        latitude=site.latitude,
        longitude=site.longitude,
    )


def _open_alerts_by_site(db: Session, user: User) -> dict[str, list[Alert]]:
    """Every open alert in the caller's organisation, grouped by site, in one query for the whole
    overview.
    """
    rows = db.scalars(select(Alert).where(Alert.state.in_(OPEN_STATES),
                                          Alert.site_id.in_(org_site_ids(user)))).all()
    grouped: dict[str, list[Alert]] = {}
    for a in rows:
        grouped.setdefault(a.site_id, []).append(a)
    return grouped


_overview_cache: dict[tuple[str, bool], tuple[float, list]] = {}


def clear_overview_cache() -> None:
    """Forget every cached overview. Call after anything that changes a card."""
    _overview_cache.clear()


@router.get("/sites", response_model=list[SiteCard])
def list_sites(include_inactive: bool = False,
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Multi-site overview (Programme Coordinator landing screen). All roles
    may read it; operators just see their own site highlighted client-side.
    Deactivated sites are left out unless `include_inactive=true`."""
    key = (user.organisation_id, include_inactive)
    ttl = settings.OVERVIEW_CACHE_SECONDS
    hit = _overview_cache.get(key)
    if ttl and hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    q = select(Site).where(Site.organisation_id == user.organisation_id)
    if not include_inactive:
        q = q.where(Site.active.is_(True))
    sites = db.scalars(
        q
        .options(selectinload(Site.crop_profile), selectinload(Site.sensor_nodes))
    ).all()
    grouped = _open_alerts_by_site(db, user)
    cards = [_card(s, grouped.get(s.id, [])) for s in sites]
    if ttl:
        _overview_cache[key] = (time.monotonic(), cards)
    return cards


@router.get("/sites/{site_id}", response_model=SiteDetail)
def site_detail(site_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One site with its effective bands, crop profile, nodes and operators."""
    site = get_site_or_404(db, site_id, user)
    grouped = _open_alerts_by_site(db, user)
    card = _card(site, grouped.get(site.id, []))
    return SiteDetail(
        **card.model_dump(),
        crop_profile=CropProfileOut.model_validate(site.crop_profile),
        thresholds=site_bands(site),
        nodes=[NodeOut.model_validate(n) for n in site.sensor_nodes],
        operators=[UserOut.model_validate(u) for u in site.operators],
    )


@router.post("/sites", response_model=SiteDetail, status_code=201)
def register_site(body: SiteCreate, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Business rule: only an administrator may register a site. Registering
    always configures crop thresholds (use-case «include» relationship) —
    here by attaching the chosen crop profile."""
    crop = find_crop(db, body.crop_name, user)
    if crop is None:
        raise HTTPException(400, f"Unknown crop: {body.crop_name}")
    site = Site(name=body.name, site_type=body.site_type, location=body.location,
                crop_profile=crop, organisation_id=user.organisation_id, verified=True)
    db.add(site)
    db.add(SensorNode(site=site, connectivity=body.connectivity))
    db.flush()  # assigns site.id for the audit entry
    audit.log(db, user.username, "site_registered",
              f"{body.name} ({body.site_type.value}) in {body.location}, crop={body.crop_name}",
              site.id)
    db.commit()
    clear_overview_cache()
    return site_detail(site.id, db, user)


@router.patch("/sites/{site_id}", response_model=SiteDetail)
def update_site(site_id: str, body: SiteUpdate, db: Session = Depends(get_db),
                user: User = ADMIN_ONLY):
    """Rename a site, or correct its location or type."""
    site = get_site_or_404(db, site_id, user)
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(site, field, value)
    if changes:
        audit.log(db, user.username, "site_updated", f"{site.name}: {changes}", site.id)
    db.commit()
    clear_overview_cache()
    return site_detail(site.id, db, user)


@router.patch("/sites/{site_id}/thresholds", response_model=SiteBands)
def update_thresholds(site_id: str, body: ThresholdUpdate,
                      db: Session = Depends(get_db), user: User = THRESHOLD_MANAGERS):
    """Business rule: threshold changes are admin or coordinator only, and
    every change is tamper-logged with operator id, old and new value
    (SRS 5.4).

    Changes are stored as overrides on this site only. The crop profile is
    shared by every site (in every organisation) growing that crop, so
    editing it in place would silently move other farms' alert bands.
    Switching crop clears the site's overrides: they were tuned for the old
    crop."""
    site = get_site_or_404(db, site_id, user)

    crop = None
    if body.crop_name:
        crop = find_crop(db, body.crop_name, user)
        if crop is None:
            raise HTTPException(400, f"Unknown crop: {body.crop_name}")

    changes = body.model_dump(exclude_none=True, exclude={"crop_name"})
    overrides = {} if crop is not None else {
        o.parameter: (o.band_min, o.band_max) for o in site.threshold_overrides}
    base = crop or site.crop_profile

    def effective(param: Parameter) -> tuple[float, float]:
        """The band for a parameter: the site override if there is one, else the crop's."""
        return overrides.get(param, base.band(param))

    # Validate the bands as they would look after the update, before
    # touching anything: an inverted band (min > max) makes every reading
    # out-of-band and would page every operator at the site.
    new_bands: dict[Parameter, tuple[float, float]] = {}
    for param in Parameter:
        lo, hi = effective(param)
        lo = changes.get(f"{param.value}_min", lo)
        hi = changes.get(f"{param.value}_max", hi)
        if lo > hi:
            raise HTTPException(422, f"{param.value}_min ({lo:g}) must not exceed "
                                     f"{param.value}_max ({hi:g})")
        new_bands[param] = (lo, hi)

    if crop is not None:
        audit.log(db, user.username, "threshold_changed",
                  f"crop switched {site.crop_profile.crop_name} -> {crop.crop_name}", site.id)
        site.crop_profile = crop
        site.threshold_overrides.clear()

    for param in Parameter:
        old, new = effective(param), new_bands[param]
        if old == new:
            continue
        for end, before, after in (("min", old[0], new[0]), ("max", old[1], new[1])):
            if before != after:
                audit.log(db, user.username, "threshold_changed",
                          f"{site.name} {param.value}_{end}: {before:g} -> {after:g}", site.id)
        existing = next((o for o in site.threshold_overrides if o.parameter == param), None)
        if existing is None:
            site.threshold_overrides.append(
                SiteThreshold(parameter=param, band_min=new[0], band_max=new[1]))
        else:
            existing.band_min, existing.band_max = new
    db.commit()
    clear_overview_cache()
    db.refresh(site)
    return site_bands(site)


@router.delete("/sites/{site_id}/thresholds/{parameter}", response_model=SiteBands)
def reset_threshold(site_id: str, parameter: Parameter,
                    db: Session = Depends(get_db), user: User = THRESHOLD_MANAGERS):
    """Drop this site's override for one parameter so it follows the crop
    default again. Resetting a parameter that has no override is a no-op."""
    site = get_site_or_404(db, site_id, user)
    existing = next((o for o in site.threshold_overrides if o.parameter == parameter), None)
    if existing is not None:
        old = (existing.band_min, existing.band_max)
        site.threshold_overrides.remove(existing)
        new = site.crop_profile.band(parameter)
        audit.log(db, user.username, "threshold_changed",
                  f"{site.name} {parameter.value} reset to crop default: "
                  f"{old[0]:g}-{old[1]:g} -> {new[0]:g}-{new[1]:g}", site.id)
        db.commit()
        clear_overview_cache()
        db.refresh(site)
    return site_bands(site)


def _set_active(db: Session, site_id: str, user: User, active: bool) -> SiteDetail:
    """Deactivate or reactivate a site, audited. Deactivating also closes its open alerts."""
    site = get_site_or_404(db, site_id, user)
    if site.active != active:
        site.active = active
        audit.log(db, user.username, "site_reactivated" if active else "site_deactivated",
                  site.name, site.id)
        if not active:
            # Nobody is going to act on these any more; leaving them open
            # would keep banners up and the site's channels "sustained".
            for alert in db.scalars(select(Alert).where(Alert.site_id == site.id,
                                                        Alert.state.in_(OPEN_STATES))):
                retire(alert, "site_deactivated")
                audit.log(db, user.username, "alert_closed",
                          f"{alert.parameter.value} alert closed: site deactivated", site.id)
        db.commit()
        clear_overview_cache()
    return site_detail(site.id, db, user)


@router.post("/sites/{site_id}/deactivate", response_model=SiteDetail)
def deactivate_site(site_id: str, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Soft delete. The site's history stays; it stops being simulated and
    drops out of the overview. Nothing is ever hard-deleted, because the
    audit trail must keep pointing at real sites."""
    return _set_active(db, site_id, user, False)


@router.post("/sites/{site_id}/reactivate", response_model=SiteDetail)
def reactivate_site(site_id: str, db: Session = Depends(get_db), user: User = ADMIN_ONLY):
    """Bring a deactivated site back into the overview, simulation and rule engine."""
    return _set_active(db, site_id, user, True)


@router.post("/sites/{site_id}/nodes", response_model=NodeOut, status_code=201)
def add_node(site_id: str, body: NodeCreate, db: Session = Depends(get_db),
             user: User = ADMIN_ONLY):
    """Register an extra sensor node, e.g. a second reservoir or a separate
    air-quality box in a bigger greenhouse."""
    site = get_site_or_404(db, site_id, user)
    if any(n.label == body.label for n in site.sensor_nodes):
        raise HTTPException(409, f"{site.name} already has a node called {body.label}")
    node = SensorNode(site=site, label=body.label, connectivity=body.connectivity)
    db.add(node)
    audit.log(db, user.username, "node_added", f"{site.name}: {body.label}", site.id)
    db.commit()
    clear_overview_cache()
    return node


def _node_or_404(db: Session, site_id: str, node_id: str, user: User) -> SensorNode:
    """A node at the site, or 404."""
    site = get_site_or_404(db, site_id, user)
    node = next((n for n in site.sensor_nodes if n.id == node_id), None)
    if node is None:
        raise HTTPException(404, "Node not found")
    return node


@router.post("/sites/{site_id}/nodes/{node_id}/key", response_model=NodeKey)
def issue_node_key(site_id: str, node_id: str, db: Session = Depends(get_db),
                   user: User = ADMIN_ONLY):
    """Issue (or rotate) the key a physical node uses to post readings. The
    response is the only time the key is ever visible; flash it onto the
    device then. Rotating immediately invalidates the old key."""
    node = _node_or_404(db, site_id, node_id, user)
    rotated = node.key_hash is not None
    key = issue_key(node)
    audit.log(db, user.username, "node_key_rotated" if rotated else "node_key_issued",
              f"{node.site.name}: {node.label} ({node.key_prefix}…)", node.site_id)
    db.commit()
    clear_overview_cache()
    return NodeKey(node_id=node.id, device_key=key)


@router.delete("/sites/{site_id}/nodes/{node_id}/key", status_code=204)
def revoke_node_key(site_id: str, node_id: str, db: Session = Depends(get_db),
                    user: User = ADMIN_ONLY):
    """Revoke a node's key, e.g. when a device is lost or stolen."""
    node = _node_or_404(db, site_id, node_id, user)
    if node.key_hash is not None:
        revoke_key(node)
        audit.log(db, user.username, "node_key_revoked",
                  f"{node.site.name}: {node.label}", node.site_id)
        db.commit()
        clear_overview_cache()


@router.get("/sites/{site_id}/weather")
def site_weather(site_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Five-day forecast and heat/heavy-rain warnings for the site."""
    from .. import weather

    site = get_site_or_404(db, site_id, user)
    if site.latitude is None or site.longitude is None:
        return {"available": False, "reason": "no_coordinates", "days": [], "warnings": []}
    days = weather.forecast(site.latitude, site.longitude)
    if days is None:
        return {"available": False, "reason": "unavailable", "days": [], "warnings": []}
    return {"available": True, "days": days, "warnings": weather.warnings(days)}


class PauseIn(BaseModel):
    """How long to pause a site's alerts."""
    minutes: int = Field(ge=5, le=24 * 60)


def _pausable_site(db: Session, site_id: str, user: User) -> Site:
    """The site, if this user may pause it: operators only their own, others any site."""
    site = get_site_or_404(db, site_id, user)
    if user.site_id is not None and user.site_id != site.id:
        raise HTTPException(403, "You can only pause alerts for your own site")
    return site


@router.post("/sites/{site_id}/pause")
def pause_alerts(site_id: str, body: PauseIn, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """Maintenance mode: no new alerts for `minutes`. Open alerts still
    resolve normally. Operators may pause only their own site; it is audited."""
    site = _pausable_site(db, site_id, user)
    site.alerts_paused_until = utcnow() + timedelta(minutes=body.minutes)
    audit.log(db, user.username, "alerts_paused",
              f"{site.name}: paused for {body.minutes} min", site.id)
    db.commit()
    clear_overview_cache()
    return {"alerts_paused_until": site.alerts_paused_until}


@router.delete("/sites/{site_id}/pause", status_code=204)
def resume_alerts(site_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """End maintenance mode early."""
    site = _pausable_site(db, site_id, user)
    site.alerts_paused_until = None
    audit.log(db, user.username, "alerts_resumed", site.name, site.id)
    db.commit()
    clear_overview_cache()
