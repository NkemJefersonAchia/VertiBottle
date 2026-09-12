"""The maintenance loop runs independently of the simulator."""

import asyncio
import contextlib

from app import maintenance
from app.config import settings


def test_loop_survives_a_failing_pass(SessionFactory, seeded_db, monkeypatch):
    """One failing pass does not stop the maintenance loop."""
    monkeypatch.setattr(maintenance, "session_scope", lambda: SessionFactory())
    monkeypatch.setattr(settings, "MAINTENANCE_INTERVAL_SECONDS", 0.01)
    loop = maintenance.Maintenance()
    real = loop.run_once
    calls = {"n": 0}

    def flaky(db):
        """Fail on the first pass, then run normally."""
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient DB blip")
        real(db)

    monkeypatch.setattr(loop, "run_once", flaky)

    async def drive():
        task = asyncio.create_task(loop.run())
        for _ in range(500):
            if calls["n"] >= 3:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(drive())
    assert calls["n"] >= 3 and loop.passes >= 2


def test_housekeeping_only_on_every_nth_pass(seeded_db, monkeypatch):
    """Housekeeping runs once every HOUSEKEEPING_EVERY passes, not on every one."""
    runs = []
    monkeypatch.setattr(maintenance, "housekeeping", lambda db: runs.append(1))
    loop = maintenance.Maintenance()
    for _ in range(maintenance.HOUSEKEEPING_EVERY + 1):
        loop.run_once(seeded_db)
    assert len(runs) == 2  # pass 0 and pass HOUSEKEEPING_EVERY


def test_overdue_task_texts_the_assignee(seeded_db, monkeypatch):
    """An overdue task is texted to its assignee in their language."""
    from datetime import timedelta

    from app import maintenance, providers
    from app.models import Site, Task, User, utcnow

    sent = []
    monkeypatch.setattr(providers, "deliver",
                        lambda ch, to, msg, subject="": sent.append((ch, to, msg)))
    site = seeded_db.query(Site).first()
    person = seeded_db.query(User).filter(User.username == "admin").one()
    person.phone, person.language = "+237670000001", "fr"
    seeded_db.add(Task(site_id=site.id, title="Rincer les filtres", assigned_to=person.id,
                       due_on=utcnow() - timedelta(hours=1)))
    seeded_db.flush()
    assert maintenance.remind_overdue_tasks(seeded_db) == 1
    assert sent and sent[0][1] == "+237670000001" and "en retard" in sent[0][2]


def test_low_battery_flagged_once_a_day(seeded_db):
    """A low battery is flagged once, not on every pass."""
    from app import maintenance
    from app.models import SensorNode

    node = seeded_db.query(SensorNode).first()
    node.battery_pct = 12
    seeded_db.flush()
    assert maintenance.flag_low_batteries(seeded_db) == 1
    assert maintenance.flag_low_batteries(seeded_db) == 0


def test_unanswered_alert_is_closed_after_the_timeout(seeded_db):
    """An alert nobody acknowledges is closed as timed out."""
    from datetime import timedelta

    from app.models import utcnow
    from tests.conftest import get_site, make_alert
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    alert.notified_at = utcnow() - timedelta(seconds=settings.ALERT_ACK_TIMEOUT_SECONDS + 5)
    seeded_db.commit()
    (closed,) = maintenance.sweep_ack_timeouts(seeded_db)
    assert closed.id == alert.id and closed.close_reason == "timeout_expired"


def test_fresh_alert_is_not_timed_out(seeded_db):
    """An alert still inside the window stays open."""
    from tests.conftest import get_site, make_alert
    make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    assert maintenance.sweep_ack_timeouts(seeded_db) == []


def test_acknowledged_alert_is_not_timed_out(seeded_db):
    """Only unacknowledged alerts time out."""
    from datetime import timedelta

    from app.models import AlertState, utcnow
    from tests.conftest import get_site, make_alert
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"),
                       state=AlertState.acknowledged)
    alert.notified_at = utcnow() - timedelta(days=1)
    seeded_db.commit()
    assert maintenance.sweep_ack_timeouts(seeded_db) == []


def test_timeout_is_audited(seeded_db):
    """Closing on timeout leaves an alert_timeout_closed audit entry."""
    from datetime import timedelta

    from app.models import AuditLog, utcnow
    from tests.conftest import get_site, make_alert
    alert = make_alert(seeded_db, get_site(seeded_db, "GSS Maroua"))
    alert.notified_at = utcnow() - timedelta(days=1)
    seeded_db.commit()
    maintenance.sweep_ack_timeouts(seeded_db)
    assert seeded_db.query(AuditLog).filter_by(action="alert_timeout_closed").count() == 1


def test_stock_without_reorder_level_is_never_low(seeded_db):
    """Items with no reorder level are not flagged, even when empty."""
    from app.models import StockItem
    from tests.conftest import get_site
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(StockItem(site_id=site.id, name="Twine", unit="pcs", quantity=0,
                            reorder_level=0))
    seeded_db.flush()
    assert maintenance.flag_low_stock(seeded_db) == 0


def test_healthy_battery_is_not_flagged(seeded_db):
    """A battery above the threshold is not flagged."""
    from app.models import SensorNode
    for node in seeded_db.query(SensorNode).all():
        node.battery_pct = settings.LOW_BATTERY_PCT + 30
    seeded_db.flush()
    assert maintenance.flag_low_batteries(seeded_db) == 0


def test_battery_check_can_be_switched_off(seeded_db, monkeypatch):
    """With LOW_BATTERY_PCT at 0 no battery is flagged."""
    from app.models import SensorNode
    monkeypatch.setattr(settings, "LOW_BATTERY_PCT", 0)
    seeded_db.query(SensorNode).first().battery_pct = 1
    seeded_db.flush()
    assert maintenance.flag_low_batteries(seeded_db) == 0


def test_old_readings_are_pruned(seeded_db, monkeypatch):
    """Readings older than the retention window are deleted; newer ones stay."""
    from datetime import timedelta

    from app.models import Parameter, Reading, utcnow
    from tests.conftest import get_site
    monkeypatch.setattr(settings, "RETENTION_HOURS", 24)
    site = get_site(seeded_db, "GSS Maroua")
    for hours in (1, 30):
        seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                              parameter=Parameter.ph, value=6.0,
                              ts=utcnow() - timedelta(hours=hours)))
    seeded_db.flush()
    maintenance.prune_old_data(seeded_db)
    assert seeded_db.query(Reading).count() == 1


def test_pruning_keeps_operator_audit_entries(seeded_db, monkeypatch):
    """Old per-reading audit rows go, but other audit entries are kept."""
    from datetime import timedelta

    from app import audit
    from app.models import AuditLog, utcnow
    from tests.conftest import get_site
    monkeypatch.setattr(settings, "RETENTION_HOURS", 24)
    site = get_site(seeded_db, "GSS Maroua")
    audit.log(seeded_db, "node", "reading", "ph 6.0", site.id)
    audit.log(seeded_db, "admin", "site_renamed", "x", site.id)
    seeded_db.flush()
    for row in seeded_db.query(AuditLog).filter(AuditLog.action.in_(("reading",
                                                                      "site_renamed"))):
        row.ts = utcnow() - timedelta(days=3)
    seeded_db.flush()
    maintenance.prune_old_data(seeded_db)
    actions = {a for (a,) in seeded_db.query(AuditLog.action)}
    assert "site_renamed" in actions and "reading" not in actions


def test_pruning_can_be_switched_off(seeded_db, monkeypatch):
    """With RETENTION_HOURS at 0 nothing is deleted."""
    from datetime import timedelta

    from app.models import Parameter, Reading, utcnow
    from tests.conftest import get_site
    monkeypatch.setattr(settings, "RETENTION_HOURS", 0)
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                          parameter=Parameter.ph, value=6.0, ts=utcnow() - timedelta(days=30)))
    seeded_db.flush()
    maintenance.prune_old_data(seeded_db)
    assert seeded_db.query(Reading).count() == 1


def test_unassigned_overdue_task_reminds_site_operators(seeded_db, monkeypatch):
    """An unassigned overdue task is audited once per active operator of the site."""
    from datetime import timedelta

    from app import providers
    from app.models import AuditLog, Task, utcnow
    from tests.conftest import get_site
    monkeypatch.setattr(providers, "deliver", lambda *a, **k: "sent")
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Task(site_id=site.id, title="Flush lines",
                       due_on=utcnow() - timedelta(hours=2)))
    seeded_db.flush()
    maintenance.remind_overdue_tasks(seeded_db)
    entries = seeded_db.query(AuditLog).filter_by(action="task_overdue").all()
    assert len(entries) == len([u for u in site.operators if u.active]) > 0


def test_task_reminder_waits_for_quiet_hours(seeded_db, monkeypatch):
    """No text is sent to someone inside their quiet hours."""
    from app import notifier, providers
    from app.models import Task, User
    from tests.conftest import get_site
    sent = []
    monkeypatch.setattr(providers, "deliver", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(notifier, "_local_hour", lambda: 23)
    person = seeded_db.query(User).filter_by(username="school_op").one()
    person.quiet_start, person.quiet_end = 22, 6
    maintenance._send_task_reminder(person, get_site(seeded_db, "GSS Maroua"),
                                    Task(title="Check pump"))
    assert sent == []


def test_task_reminder_falls_back_to_email(seeded_db, monkeypatch):
    """Someone without a phone gets the reminder by e-mail."""
    from app import providers
    from app.models import Channel, Task, User
    from tests.conftest import get_site
    sent = []
    monkeypatch.setattr(providers, "deliver",
                        lambda ch, to, msg, subject="": sent.append((ch, to, subject)))
    person = User(username="x", name="X", phone=None, email="x@example.org", language="en")
    maintenance._send_task_reminder(person, get_site(seeded_db, "GSS Maroua"),
                                    Task(title="Check pump"))
    assert sent == [(Channel.email, "x@example.org", "Overdue task")]


def test_task_reminder_in_french(seeded_db, monkeypatch):
    """French speakers get the reminder in French."""
    from app import providers
    from app.models import Task, User
    from tests.conftest import get_site
    sent = []
    monkeypatch.setattr(providers, "deliver", lambda ch, to, msg, subject="": sent.append(msg))
    person = User(username="y", name="Y", phone="+237600000001", language="fr")
    maintenance._send_task_reminder(person, get_site(seeded_db, "GSS Maroua"),
                                    Task(title="Nettoyer"))
    assert "en retard" in sent[0] and "Nettoyer" in sent[0]
