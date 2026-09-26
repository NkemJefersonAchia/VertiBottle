"""Daily digest: one short summary per coordinator of the last 24 hours."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import planner, providers
from .models import (
    Alert,
    Channel,
    Equipment,
    Harvest,
    Order,
    PlantIssue,
    Role,
    SeedTray,
    Site,
    User,
    utcnow,
)
from .routers.issues import active_withholding


def build_digest(db: Session, organisation_id: str) -> str:
    """The daily summary text for an organisation: per active site, the last day's alerts, those
    still open and kg harvested, then any open plant issues, seed trays due for planting out,
    orders due within two days and equipment that is broken or due for service,
    sowings due within a week, and the end of any spray withholding period.
    """
    since = utcnow() - timedelta(days=1)
    sites = db.scalars(select(Site).where(Site.organisation_id == organisation_id,
                                          Site.active.is_(True)).order_by(Site.name)).all()
    lines = ["VertiBottle daily summary"]
    for site in sites:
        alerts = db.scalar(select(func.count(Alert.id)).where(
            Alert.site_id == site.id, Alert.created_at >= since, Alert.raised_at.is_not(None)))
        open_ = db.scalar(select(func.count(Alert.id)).where(
            Alert.site_id == site.id, Alert.closed_at.is_(None), Alert.resolved_at.is_(None),
            Alert.raised_at.is_not(None)))
        kg = db.scalar(select(func.sum(Harvest.quantity_kg)).where(
            Harvest.site_id == site.id, Harvest.harvested_on >= since)) or 0
        line = f"- {site.name}: {alerts} alert(s), {open_} open, {kg:g} kg harvested"
        issues = db.scalar(select(func.count(PlantIssue.id)).where(
            PlantIssue.site_id == site.id, PlantIssue.resolved_at.is_(None)))
        if issues:
            line += f", {issues} plant issue(s) open"
        trays = db.scalars(select(SeedTray).where(SeedTray.site_id == site.id,
                                                  SeedTray.closed_at.is_(None))).all()
        due = sum(1 for tray in trays if tray.ready_on <= utcnow())
        if due:
            line += f", {due} seed tray(s) ready to plant out"
        orders = db.scalar(select(func.count(Order.id)).where(
            Order.site_id == site.id, Order.status == "open",
            Order.due_on <= utcnow().date() + timedelta(days=2)))
        if orders:
            line += f", {orders} order(s) due"
        items = db.scalars(select(Equipment).where(Equipment.site_id == site.id)).all()
        attention = sum(1 for i in items if i.status == "broken" or i.service_due)
        if attention:
            line += f", {attention} equipment item(s) need attention"
        week = utcnow().date() + timedelta(days=7)
        sowings = sum(1 for p in planner.sowing_plan(db, site) if p.sow_by <= week)
        if sowings:
            line += f", {sowings} sowing(s) due"
        held = active_withholding(db, site.id)
        if held:
            line += f", do not harvest before {held[0].safe_on}"
        lines.append(line)
    return "\n".join(lines)


def send_digests(db: Session) -> int:
    """E-mail the digest to every active coordinator/admin with an address."""
    sent = 0
    users = db.scalars(select(User).where(User.active.is_(True), User.email.is_not(None),
                                          User.role.in_((Role.coordinator, Role.admin)))).all()
    cache: dict[str, str] = {}
    for u in users:
        if u.organisation_id not in cache:
            cache[u.organisation_id] = build_digest(db, u.organisation_id)
        providers.deliver(Channel.email, u.email, cache[u.organisation_id],
                          subject="VertiBottle daily summary")
        sent += 1
    return sent
