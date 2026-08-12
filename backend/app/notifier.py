"""Notification dispatcher (FR 5, activity diagram step 3).

The dashboard banner channel is implemented for real: a Notification row
with channel=dashboard is picked up by the frontend's poll loop and shown
as a live banner.

Email, SMS and USSD-push are stubbed: no SMTP/SMS/USSD provider exists in
this environment, so instead of sending we persist a Notification row with
status="simulated" containing the exact message that *would* have gone out
(SRS 3.1 formats). The admin panel renders these so the demo can show the
full multi-channel story without external accounts.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, providers
from .config import settings
from .models import Alert, Channel, Notification, Site, User, utcnow

PARAM_LABELS = {
    "ph": {"en": "pH", "fr": "pH"},
    "ec": {"en": "EC", "fr": "CE"},
    "water_temp": {"en": "water temperature", "fr": "température de l'eau"},
    "air_temp": {"en": "air temperature", "fr": "température de l'air"},
    "humidity": {"en": "humidity", "fr": "humidité"},
    "water_level": {"en": "water level", "fr": "niveau d'eau"},
    "light": {"en": "light", "fr": "luminosité"},
}

PARAM_UNITS = {
    "ph": "", "ec": " µS/cm", "water_temp": " °C", "air_temp": " °C",
    "humidity": " %", "water_level": " cm", "light": " lux",
}


def _fmt(value: float) -> str:
    """A reading for a message: whole or one-decimal values as-is, anything finer rounded to one
    decimal.
    """
    return f"{value:g}" if value == round(value, 1) else f"{value:.1f}"


def build_message(alert: Alert, site: Site, channel: Channel, lang: str) -> str:
    """One consistent alert text across all channels (SRS 3.1 'consistent
    terminology in alerts'), with the SMS variant kept under 160 chars."""
    p = alert.parameter.value
    label = PARAM_LABELS[p][lang]
    unit = PARAM_UNITS[p]
    val = _fmt(alert.trigger_value) + unit
    band = f"{_fmt(alert.band_min)}-{_fmt(alert.band_max)}{unit}"

    if channel is Channel.sms:
        # SRS 3.1 format, < 160 chars:
        # "VertiBottle ALERT: <site> pH 4.8 (target 5.5-6.5). Check now. Reply ACK..."
        if lang == "fr":
            return (f"VertiBottle ALERTE: {site.name} {label} {val} "
                    f"(cible {band}). Verifiez maintenant. Repondez ACK pour confirmer.")
        return (f"VertiBottle ALERT: {site.name} {label} {val} "
                f"(target {band}). Check now. Reply ACK to acknowledge.")

    if lang == "fr":
        return (f"Alerte {site.name} : {label} = {val}, hors de la plage cible {band}. "
                f"Une intervention est nécessaire.")
    return (f"Alert at {site.name}: {label} is {val}, outside the target band {band}. "
            f"Action is needed.")


def _under_daily_limit(db: Session, site_id: str, channel: Channel) -> bool:
    """SRS business rule: max 20 dispatches per channel per site per day."""
    since = utcnow() - timedelta(days=1)
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.site_id == site_id,
            Notification.channel == channel,
            Notification.sent_at >= since,
        )
    )
    return (count or 0) < settings.NOTIFICATION_DAILY_LIMIT


def in_quiet_hours(user: User, hour: int) -> bool:
    """True when `hour` (0-23, local) falls in the user's quiet window.
    Windows may wrap midnight, e.g. 22 -> 6."""
    start, end = user.quiet_start, user.quiet_end
    if start is None or end is None or start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end


def _local_hour() -> int:
    """The hour on the farm's clock (UTC shifted by LOCAL_UTC_OFFSET_HOURS), used for quiet
    hours.
    """
    return (utcnow() + timedelta(hours=settings.LOCAL_UTC_OFFSET_HOURS)).hour


def dispatch(db: Session, alert: Alert, site: Site) -> list[Notification]:
    """Fan an alert out to every operator of the site on every channel that
    applies to them (activity diagram: fork into dashboard/email/SMS/USSD).
    Returns the created Notification rows; caller commits."""
    created: list[Notification] = []
    operators: list[User] = [u for u in site.operators if u.active]

    for op in operators:
        lang = op.language or "en"
        # Dashboard banner: always, for every operator (SRS 2.1 step 9).
        channels: list[tuple[Channel, str, str]] = [
            (Channel.dashboard, op.username, "delivered")
        ]
        quiet = alert.severity != "critical" and in_quiet_hours(op, _local_hour())
        if quiet:
            audit.log(db, "system", "notification_quiet_hours",
                      f"{op.username}: only dashboard during quiet hours", site.id)
        if op.email and not quiet:
            channels.append((Channel.email, op.email, "simulated"))
        if op.phone and not quiet:
            channels.append((Channel.sms, op.phone, "simulated"))
            channels.append((Channel.ussd, op.phone, "simulated"))

        for channel, recipient, status in channels:
            message = build_message(alert, site, channel, lang)
            if not _under_daily_limit(db, site.id, channel):
                audit.log(db, "system", "notification_rate_limited",
                          f"{channel.value} limit reached for site", site.id)
                continue
            external_id = None
            if channel is not Channel.dashboard:
                if settings.NOTIFY_QUEUE:
                    status = "queued"  # sent by deliver_queued on the next pass
                else:
                    status, external_id = providers.deliver_with_id(
                        channel, recipient, message, subject=f"VertiBottle alert: {site.name}")
            note = Notification(
                alert_id=alert.id,
                site_id=site.id,
                channel=channel,
                recipient=recipient,
                message=message,
                status=status,
                external_id=external_id,
            )
            db.add(note)
            created.append(note)
            audit.log(db, "system", "notification_dispatched",
                      f"{channel.value} to {recipient} for {alert.parameter.value} alert",
                      site.id)
    return created


def deliver_queued(db: Session, limit: int = 50) -> int:
    """Send queued notifications, oldest first. Runs from the maintenance
    loop so a slow SMS gateway or SMTP server never holds up ingestion or
    the rule engine. Caller commits."""
    rows = db.scalars(select(Notification).where(Notification.status == "queued")
                      .order_by(Notification.sent_at).limit(limit)).all()
    for note in rows:
        site = db.get(Site, note.site_id)
        note.status, note.external_id = providers.deliver_with_id(
            note.channel, note.recipient, note.message,
            subject=f"VertiBottle alert: {site.name}")
        note.sent_at = utcnow()
    if rows:
        db.flush()
    return len(rows)
