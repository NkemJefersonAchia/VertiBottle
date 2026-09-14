"""White-box unit tests for the notification dispatcher: message formats
(SRS 3.1), per-language rendering, channel fan-out and the daily rate limit
business rule."""

from app import notifier
from app.config import settings
from app.models import AlertState, AuditLog, Channel, Parameter
from tests.conftest import get_site, make_alert


def test_sms_format_matches_srs_and_length(seeded_db):
    """SRS 3.1: 'VertiBottle ALERT: <site> pH 4.8 (target 5.5-6.5). Check
    now. Reply ACK to acknowledge.' and under 160 characters."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, trigger_value=4.8)
    msg = notifier.build_message(alert, site, Channel.sms, "en")
    assert msg.startswith("VertiBottle ALERT: GSS Maroua Bottle Farm pH 4.8")
    assert "(target 5.5-6.5)" in msg
    assert "Reply ACK" in msg
    assert len(msg) < 160


def test_sms_french(seeded_db):
    """A French SMS uses French wording and parameter names and stays under 160 characters."""
    site = get_site(seeded_db, "Makabay")
    alert = make_alert(seeded_db, site, parameter=Parameter.ec, trigger_value=2500)
    msg = notifier.build_message(alert, site, Channel.sms, "fr")
    assert msg.startswith("VertiBottle ALERTE:")
    assert "CE" in msg  # French label for EC
    assert len(msg) < 160


def test_dashboard_message_has_units_and_band(seeded_db):
    """The dashboard message shows the value with its unit and the target band."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, parameter=Parameter.water_temp, trigger_value=31.0)
    msg = notifier.build_message(alert, site, Channel.dashboard, "en")
    assert "31 °C" in msg
    assert "18-26 °C" in msg


def test_dispatch_fans_out_per_operator_contacts(seeded_db):
    """GSS Maroua's operator (school_op) has phone + email, so one alert
    must produce dashboard + email + sms + ussd notifications."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, state=AlertState.alert_raised)
    created = notifier.dispatch(seeded_db, alert, site)
    seeded_db.commit()
    channels = {n.channel for n in created}
    assert channels == {Channel.dashboard, Channel.email, Channel.sms, Channel.ussd}
    # Banner is the real channel; the rest are explicitly simulated.
    statuses = {n.channel: n.status for n in created}
    assert statuses[Channel.dashboard] == "delivered"
    assert statuses[Channel.sms] == "simulated"


def test_dispatch_no_email_channel_for_operator_without_email(seeded_db):
    """cb_op (Makabay) has a phone but no email address."""
    site = get_site(seeded_db, "Makabay")
    alert = make_alert(seeded_db, site, state=AlertState.alert_raised)
    created = notifier.dispatch(seeded_db, alert, site)
    channels = {n.channel for n in created}
    assert Channel.email not in channels
    assert Channel.ussd in channels


def test_dispatch_uses_operator_language(seeded_db):
    """Each operator's messages are in their own language."""
    site = get_site(seeded_db, "Makabay")  # cb_op is French
    alert = make_alert(seeded_db, site, state=AlertState.alert_raised)
    created = notifier.dispatch(seeded_db, alert, site)
    sms = next(n for n in created if n.channel == Channel.sms)
    assert "ALERTE" in sms.message


def test_daily_rate_limit_enforced_and_audited(seeded_db, monkeypatch):
    """Business rule: max N dispatches per channel per site per day. Once
    the cap is reached the send is skipped and the skip itself is logged."""
    monkeypatch.setattr(settings, "NOTIFICATION_DAILY_LIMIT", 1)
    site = get_site(seeded_db, "GSS Maroua")

    a1 = make_alert(seeded_db, site, state=AlertState.alert_raised)
    first = notifier.dispatch(seeded_db, a1, site)
    seeded_db.commit()
    assert len(first) == 4  # one per channel, cap not yet hit

    a2 = make_alert(seeded_db, site, state=AlertState.alert_raised,
                    parameter=Parameter.ec, trigger_value=2500)
    second = notifier.dispatch(seeded_db, a2, site)
    seeded_db.commit()
    assert second == []  # every channel at its cap

    skips = seeded_db.query(AuditLog).filter_by(action="notification_rate_limited").count()
    assert skips == 4


def test_rate_limit_is_per_site(seeded_db, monkeypatch):
    """The daily notification limit counts per site, so one noisy site cannot silence another."""
    monkeypatch.setattr(settings, "NOTIFICATION_DAILY_LIMIT", 1)
    maroua = get_site(seeded_db, "GSS Maroua")
    salak = get_site(seeded_db, "Salak")
    notifier.dispatch(seeded_db, _raised(seeded_db, maroua), maroua)
    seeded_db.commit()
    # Maroua's cap must not affect Salak.
    created = notifier.dispatch(seeded_db, _raised(seeded_db, salak), salak)
    assert len(created) > 0


def test_inactive_operator_gets_nothing(seeded_db):
    """Deactivated operators are not notified."""
    site = get_site(seeded_db, "GSS Maroua")
    for op in site.operators:
        op.active = False
    seeded_db.commit()
    created = notifier.dispatch(seeded_db, _raised(seeded_db, site), site)
    assert created == []


def _raised(db, site):
    """A raised alert at the site."""
    return make_alert(db, site, state=AlertState.alert_raised)


def test_values_are_rounded_to_one_decimal():
    """Whole and one-decimal values print as they are; finer ones round to one decimal."""
    assert notifier._fmt(6.0) == "6"
    assert notifier._fmt(5.5) == "5.5"
    assert notifier._fmt(4.83) == "4.8"


def test_dashboard_message_in_french(seeded_db):
    """The dashboard message is translated, including the parameter name."""
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, parameter=Parameter.humidity, trigger_value=92)
    msg = notifier.build_message(alert, site, Channel.dashboard, "fr")
    assert msg.startswith("Alerte ") and "humidité = 92 %" in msg


def test_every_parameter_has_labels_in_both_languages():
    """Each parameter has an English and a French label and a unit entry."""
    for p in Parameter:
        assert set(notifier.PARAM_LABELS[p.value]) == {"en", "fr"}
        assert p.value in notifier.PARAM_UNITS


def test_sms_stays_under_160_for_every_parameter(seeded_db):
    """Every parameter's SMS, in both languages, fits in one text."""
    site = get_site(seeded_db, "GSS Maroua")
    for p in Parameter:
        alert = make_alert(seeded_db, site, parameter=p, trigger_value=1234.5)
        for lang in ("en", "fr"):
            assert len(notifier.build_message(alert, site, Channel.sms, lang)) < 160


def test_critical_alert_ignores_quiet_hours(seeded_db, monkeypatch):
    """Critical alerts go out on every channel even during quiet hours."""
    site = get_site(seeded_db, "GSS Maroua")
    for op in site.operators:
        op.quiet_start, op.quiet_end = 0, 23
    monkeypatch.setattr(notifier, "_local_hour", lambda: 3)
    alert = _raised(seeded_db, site)
    alert.severity = "critical"
    created = notifier.dispatch(seeded_db, alert, site)
    assert Channel.sms in {n.channel for n in created}


def test_each_dispatch_is_audited(seeded_db):
    """Every notification sent leaves a notification_dispatched audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    created = notifier.dispatch(seeded_db, _raised(seeded_db, site), site)
    seeded_db.flush()
    count = seeded_db.query(AuditLog).filter_by(action="notification_dispatched").count()
    assert count == len(created)


def test_dashboard_notifications_are_delivered_immediately(seeded_db):
    """Dashboard banners are marked delivered straight away, never queued."""
    site = get_site(seeded_db, "GSS Maroua")
    created = notifier.dispatch(seeded_db, _raised(seeded_db, site), site)
    assert all(n.status == "delivered" for n in created if n.channel is Channel.dashboard)


def test_local_hour_follows_the_offset(monkeypatch):
    """The farm's hour is UTC plus the configured offset."""
    from app.models import utcnow
    monkeypatch.setattr(settings, "LOCAL_UTC_OFFSET_HOURS", 1)
    assert notifier._local_hour() == (utcnow().hour + 1) % 24


def test_deliver_queued_respects_the_limit(seeded_db, monkeypatch):
    """One pass sends at most `limit` queued notifications."""
    from app import providers
    from app.models import Notification
    site = get_site(seeded_db, "GSS Maroua")
    alert = _raised(seeded_db, site)
    for i in range(3):
        seeded_db.add(Notification(alert_id=alert.id, site_id=site.id, channel=Channel.sms,
                                   recipient=f"+23760000000{i}", message="x", status="queued"))
    seeded_db.flush()
    monkeypatch.setattr(providers, "deliver_with_id", lambda *a, **k: ("sent", None))
    assert notifier.deliver_queued(seeded_db, limit=2) == 2
    assert seeded_db.query(Notification).filter_by(status="queued").count() == 1


def test_quiet_hours_leave_only_the_dashboard(seeded_db, monkeypatch):
    """During quiet hours a warning only reaches the dashboard, and that is audited."""
    site = get_site(seeded_db, "GSS Maroua")
    for op in site.operators:
        op.quiet_start, op.quiet_end = 0, 23
    monkeypatch.setattr(notifier, "_local_hour", lambda: 3)
    created = notifier.dispatch(seeded_db, _raised(seeded_db, site), site)
    seeded_db.flush()
    assert created and {n.channel for n in created} == {Channel.dashboard}
    assert seeded_db.query(AuditLog).filter_by(action="notification_quiet_hours").count()
