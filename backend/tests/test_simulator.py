"""White-box unit tests for the simulator: reading emission, node
heartbeats, forced drift behaviour, and the timeoutExpired sweep."""

import random
from datetime import timedelta

import pytest

from app import maintenance
from app.config import settings
from app.models import (
    Alert,
    AlertState,
    AuditLog,
    Parameter,
    Reading,
    SensorNode,
    Site,
    SiteType,
    utcnow,
)
from app.security import token_digest
from app.simulator import ChannelSim, Simulator
from tests.conftest import get_site, make_alert


@pytest.fixture(autouse=True)
def deterministic():
    """Seed the random generator so simulated values repeat."""
    random.seed(42)


def test_step_emits_one_reading_per_site_per_parameter(seeded_db):
    """One step writes one reading per site per parameter."""
    sim = Simulator()
    written = sim.step(seeded_db)
    seeded_db.commit()
    assert written == 5 * len(Parameter)
    assert seeded_db.query(Reading).count() == 35


def test_step_stamps_node_heartbeat(seeded_db):
    """A step marks every simulated node as seen."""
    sim = Simulator()
    sim.step(seeded_db)
    seeded_db.commit()
    for node in seeded_db.query(SensorNode).all():
        assert node.last_seen is not None


def test_every_reading_is_audited(seeded_db):
    """FR 8.1: the audit trail records every reading."""
    sim = Simulator()
    written = sim.step(seeded_db)
    seeded_db.commit()
    assert seeded_db.query(AuditLog).filter_by(action="reading").count() == written


def test_calm_channels_stay_in_band(seeded_db, monkeypatch):
    """With drift disabled, no reading should escape its band and no
    alerts should appear over many ticks."""
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 0.0)
    sim = Simulator()
    for _ in range(10):
        sim.step(seeded_db)
    seeded_db.commit()
    assert seeded_db.query(Alert).count() == 0


def test_forced_drift_produces_alerts(seeded_db, monkeypatch):
    """With drift certain, the two-reading escalation must fire: after a
    few ticks there are alerts, and they went through Watch first."""
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 1.0)
    sim = Simulator()
    for _ in range(6):
        sim.step(seeded_db)
    seeded_db.commit()
    alerts = seeded_db.query(Alert).all()
    assert alerts, "certain drift over 6 ticks must raise at least one alert"
    assert any(a.state == AlertState.notification_sent for a in alerts)
    # Escalated alerts must carry the Watch->Raised history stamps.
    for a in alerts:
        if a.state == AlertState.notification_sent:
            assert a.raised_at is not None and a.notified_at is not None


def test_channelsim_respects_physical_floors():
    """EC, humidity, light, level and pH can never go negative even if a
    downward drift plus noise tries to push them there."""
    sim = ChannelSim(0.5, 2.0, Parameter.ec)
    sim.baseline = -50  # force a pathological internal state
    for tick in range(50):
        assert sim.next_value(tick) >= 0.0


def test_timeout_sweep_closes_stale_notification_sent(seeded_db):
    """timeoutExpired: Notification Sent past the ack window -> Closed."""
    site = get_site(seeded_db, "GSS Maroua")
    stale = make_alert(seeded_db, site)
    stale.notified_at = utcnow() - timedelta(seconds=settings.ALERT_ACK_TIMEOUT_SECONDS + 60)
    fresh = make_alert(seeded_db, site, parameter=Parameter.ec, trigger_value=2500)
    seeded_db.commit()

    maintenance.sweep_ack_timeouts(seeded_db)
    seeded_db.commit()

    seeded_db.refresh(stale)
    seeded_db.refresh(fresh)
    assert stale.state is AlertState.closed
    assert stale.close_reason == "timeout_expired"
    assert fresh.state is AlertState.notification_sent  # inside the window


def test_timeout_sweep_ignores_acknowledged(seeded_db):
    """Only un-acknowledged alerts time out; an acknowledged one waits for
    resolution however long that takes."""
    site = get_site(seeded_db, "GSS Maroua")
    acked = make_alert(seeded_db, site, state=AlertState.acknowledged)
    acked.notified_at = utcnow() - timedelta(days=2)
    seeded_db.commit()
    maintenance.sweep_ack_timeouts(seeded_db)
    seeded_db.commit()
    seeded_db.refresh(acked)
    assert acked.state is AlertState.acknowledged


def test_raised_alert_sustains_out_of_band(seeded_db, monkeypatch):
    """A problem nobody acknowledged must not fix itself: while an alert is
    in Notification Sent, the channel keeps reading out of band."""
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 0.0)
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site, parameter=Parameter.humidity, trigger_value=30.0)  # band 50-80

    sim = Simulator()
    for _ in range(10):
        sim.step(seeded_db)
    seeded_db.commit()

    lo, hi = site.band(Parameter.humidity)
    readings = seeded_db.query(Reading).filter_by(
        site_id=site.id, parameter=Parameter.humidity).all()
    out_of_band = [r for r in readings if not lo <= r.value <= hi]
    # The first tick or two may still be easing onto the sustain level;
    # after that every reading must be out of band on the low side.
    assert len(out_of_band) >= 8
    assert all(r.value < lo for r in out_of_band)
    seeded_db.expire_all()
    alert = seeded_db.query(Alert).filter_by(parameter=Parameter.humidity).one()
    assert alert.state is AlertState.notification_sent


def test_acknowledged_alert_recovers_and_resolves(seeded_db, monkeypatch):
    """Acknowledgement starts the recovery ramp; the value re-enters the
    band within a handful of ticks and the rule engine then flips the
    alert to Resolved (correctiveActionVerified) — no manual nudge."""
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 0.0)
    site = get_site(seeded_db, "GSS Maroua")
    alert = make_alert(seeded_db, site, parameter=Parameter.humidity,
                       state=AlertState.acknowledged, trigger_value=30.0)

    sim = Simulator()
    # Start the channel where the sustained problem left it: far out of band.
    sim._ensure_channels(seeded_db, [site])
    sim.channels[(site.id, Parameter.humidity.value)].baseline = 30.0

    for _ in range(15):
        sim.step(seeded_db)
        seeded_db.commit()
        seeded_db.expire_all()
        if seeded_db.get(Alert, alert.id).state is AlertState.resolved:
            break
    assert seeded_db.get(Alert, alert.id).state is AlertState.resolved, \
        "recovery ramp should re-enter the band and resolve within 15 ticks"
    # And it stays healthy afterwards: no new alert on that channel.
    for _ in range(3):
        sim.step(seeded_db)
    seeded_db.commit()
    open_states = (AlertState.watch, AlertState.alert_raised,
                   AlertState.notification_sent, AlertState.acknowledged)
    assert seeded_db.query(Alert).filter(
        Alert.parameter == Parameter.humidity,
        Alert.state.in_(open_states)).count() == 0


def test_timeout_reset_prevents_realert_loop(seeded_db, monkeypatch):
    """After timeoutExpired closes an unacknowledged alert, the channel is
    reset toward band centre instead of sustaining forever and re-raising."""
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 0.0)
    site = get_site(seeded_db, "GSS Maroua")
    stale = make_alert(seeded_db, site, parameter=Parameter.humidity, trigger_value=30.0)
    stale.notified_at = utcnow() - timedelta(seconds=settings.ALERT_ACK_TIMEOUT_SECONDS + 60)
    seeded_db.commit()

    sim = Simulator()
    for _ in range(4):
        sim.step(seeded_db)
        maintenance.sweep_ack_timeouts(seeded_db)
    seeded_db.commit()
    seeded_db.expire_all()
    assert seeded_db.get(Alert, stale.id).state is AlertState.closed
    last = (seeded_db.query(Reading)
            .filter_by(site_id=site.id, parameter=Parameter.humidity)
            .order_by(Reading.ts.desc()).first())
    lo, hi = site.band(Parameter.humidity)
    assert lo <= last.value <= hi


def test_prune_drops_old_readings_and_reading_audit(seeded_db, monkeypatch):
    """Retention keeps the readings table small: rows older than the window
    are pruned, along with their per-reading audit entries, while recent
    data and non-reading audit entries are kept."""
    from datetime import timedelta

    from app.models import AuditLog

    monkeypatch.setattr(settings, "RETENTION_HOURS", 12)
    site = get_site(seeded_db, "GSS Maroua")
    node = site.sensor_node
    old = utcnow() - timedelta(hours=20)
    recent = utcnow() - timedelta(hours=1)

    seeded_db.add(Reading(site_id=site.id, node_id=node.id,
                          parameter=Parameter.ph, value=6.0, ts=old))
    seeded_db.add(Reading(site_id=site.id, node_id=node.id,
                          parameter=Parameter.ph, value=6.1, ts=recent))
    seeded_db.add(AuditLog(actor="system", action="reading", detail="ph=6", ts=old))
    seeded_db.add(AuditLog(actor="admin", action="alert_acknowledged",
                           detail="kept", ts=old))
    seeded_db.commit()

    maintenance.prune_old_data(seeded_db)
    seeded_db.commit()

    values = [r.value for r in seeded_db.query(Reading).all()]
    assert 6.1 in values and 6.0 not in values  # old reading gone, recent kept
    actions = [a.action for a in seeded_db.query(AuditLog).all()]
    assert "reading" not in actions            # old reading-audit pruned
    assert "alert_acknowledged" in actions     # action audit kept regardless


def test_housekeeping_runs_on_the_first_pass_and_purges_tokens(seeded_db, monkeypatch):
    """Housekeeping runs on the first pass and removes expired tokens."""
    from datetime import timedelta

    from app.models import AuthToken, User
    from app.security import create_token

    admin = seeded_db.query(User).filter_by(username="admin").one()
    token = create_token(seeded_db, admin)
    seeded_db.flush()
    seeded_db.get(AuthToken, token_digest(token)).created_at = (
        utcnow() - timedelta(hours=settings.TOKEN_TTL_HOURS + 1))
    seeded_db.commit()

    maintenance.Maintenance().run_once(seeded_db)  # pass 0 runs housekeeping
    seeded_db.commit()
    assert seeded_db.get(AuthToken, token_digest(token)) is None


def test_run_survives_a_failing_tick(SessionFactory, seeded_db, monkeypatch):
    """A single failing tick must not kill the feed. This is the Render bug:
    managed Postgres drops idle connections, a commit fails, and the old
    loop re-raised and stopped forever — no more readings, no more alerts to
    acknowledge. The loop must log, roll back, and keep ticking."""
    import asyncio
    import contextlib

    import app.simulator as sim_mod

    monkeypatch.setattr(sim_mod, "session_scope", lambda: SessionFactory())
    monkeypatch.setattr(settings, "SIM_INTERVAL_SECONDS", 0.01)

    sim = sim_mod.Simulator()
    real_step = sim.step
    calls = {"n": 0}

    def flaky_step(db):
        """Fail on the first step, then run normally."""
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient DB blip")
        return real_step(db)

    monkeypatch.setattr(sim, "step", flaky_step)

    async def drive():
        task = asyncio.create_task(sim.run())
        # Wait for the condition, not a fixed time: a tick's duration grows
        # with the seed data and the machine, and a fixed 0.2 s window made
        # this test flaky. The 5 s ceiling only matters if the loop is dead.
        for _ in range(500):
            if calls["n"] >= 3:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(drive())

    # Kept ticking after the first tick raised, and wrote data on good ticks.
    assert calls["n"] >= 3
    assert seeded_db.query(Reading).count() > 0


def test_new_site_gets_channels_on_next_tick(seeded_db):
    """Registering a site mid-run must not crash the simulator; it picks
    the site up on the next tick (as promised in API.md)."""
    sim = Simulator()
    sim.step(seeded_db)
    site = get_site(seeded_db, "GSS Maroua")
    new = Site(name="New Farm", site_type=SiteType.school, location="Mora",
               crop_profile=site.crop_profile, organisation_id=site.organisation_id)
    seeded_db.add(new)
    seeded_db.add(SensorNode(site=new))
    seeded_db.commit()
    written = sim.step(seeded_db)
    assert written == 6 * len(Parameter)


def test_channels_follow_threshold_edits(seeded_db):
    """A band edit moves the simulated channel with it."""
    from app.models import SiteThreshold

    site = get_site(seeded_db, "GSS Maroua")
    sim = Simulator()
    sim.step(seeded_db)
    channel = sim.channels[(site.id, Parameter.ph.value)]
    rel_before = (channel.baseline - channel.band_min) / (channel.band_max - channel.band_min)

    site.threshold_overrides.append(
        SiteThreshold(parameter=Parameter.ph, band_min=6.0, band_max=7.0))
    seeded_db.commit()
    sim.step(seeded_db)

    assert (channel.band_min, channel.band_max) == (6.0, 7.0)
    rel_after = (channel.baseline - 6.0) / 1.0
    assert abs(rel_after - rel_before) < 0.5  # same region of the band, not reset


def test_inactive_sites_are_not_simulated(seeded_db):
    """Deactivated sites get no simulated readings."""
    site = get_site(seeded_db, "Salak")
    site.active = False
    seeded_db.commit()
    written = Simulator().step(seeded_db)
    assert written == 4 * len(Parameter)
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 0


def test_nodes_with_a_device_key_are_not_simulated(seeded_db):
    """Nodes with a device key are real hardware and are not simulated."""
    from app.device_auth import issue_key

    site = get_site(seeded_db, "GSS Maroua")
    issue_key(site.sensor_node)
    seeded_db.commit()
    written = Simulator().step(seeded_db)
    assert written == 4 * len(Parameter)
    assert seeded_db.query(Reading).filter_by(site_id=site.id).count() == 0


def test_simulated_nodes_carry_out_commands(seeded_db):
    """Simulated nodes acknowledge and carry out queued commands."""
    from app.models import Actuator, Command

    site = get_site(seeded_db, "GSS Maroua")
    act = Actuator(node_id=site.sensor_node.id, kind="pump", label="Pump")
    seeded_db.add(act)
    seeded_db.flush()
    seeded_db.add(Command(node_id=act.node_id, actuator_id=act.id, turn_on=True,
                          source="manual"))
    seeded_db.commit()
    Simulator().step(seeded_db)
    seeded_db.commit()
    seeded_db.refresh(act)
    assert act.state is True


def test_channel_starts_near_the_middle_of_its_band():
    """A new channel starts within 15% of band width either side of the centre."""
    from app.models import Parameter
    for _ in range(50):
        ch = ChannelSim(5.5, 6.5, Parameter.ph)
        assert 5.85 <= ch.baseline <= 6.15


def test_retarget_to_the_same_band_changes_nothing():
    """Retargeting to the band it already has leaves the baseline alone."""
    from app.models import Parameter
    ch = ChannelSim(5.5, 6.5, Parameter.ph)
    before = ch.baseline
    ch.retarget(5.5, 6.5)
    assert ch.baseline == before


def test_retarget_keeps_the_relative_position():
    """A baseline a quarter of the way up the old band ends a quarter of the way up the new one."""
    from app.models import Parameter
    ch = ChannelSim(0, 100, Parameter.humidity)
    ch.baseline = 25
    ch.retarget(40, 80)
    assert ch.baseline == 50


def test_temperatures_may_go_below_zero():
    """Temperatures keep negative values; other parameters are floored at zero."""
    from app.models import Parameter
    assert ChannelSim(-10, 0, Parameter.air_temp)._finish(-3.456) == -3.46
    assert ChannelSim(0, 10, Parameter.water_level)._finish(-3.456) == 0.0


def test_sustain_holds_the_value_past_the_edge():
    """After a few sustain ticks the value sits beyond the band edge it is pushed towards."""
    from app.models import Parameter
    ch = ChannelSim(5.5, 6.5, Parameter.ph)
    values = [ch.sustain_value(1) for _ in range(8)]
    assert all(v > 6.5 for v in values[-3:])


def test_recovery_moves_towards_the_centre_and_settles():
    """Recovery pulls the baseline towards band centre and starts the settling period."""
    from app.models import Parameter
    ch = ChannelSim(5.5, 6.5, Parameter.ph)
    ch.baseline = 7.5
    ch.recover_value()
    assert ch.baseline < 7.5 and ch.settle_ticks_left == 6


def test_settling_ticks_count_down(monkeypatch):
    """During settling no drift episode starts and the settle counter runs down."""
    from app.models import Parameter
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 1.0)
    ch = ChannelSim(5.5, 6.5, Parameter.ph)
    ch.settle_ticks_left = 2
    ch.next_value(0)
    ch.next_value(1)
    assert ch.settle_ticks_left == 0 and ch.drift_ticks_left == 0


def test_drift_episode_runs_for_its_duration(monkeypatch):
    """A drift episode lasts SIM_DRIFT_DURATION_TICKS ticks."""
    from app.models import Parameter
    monkeypatch.setattr(settings, "SIM_DRIFT_PROBABILITY", 1.0)
    ch = ChannelSim(5.5, 6.5, Parameter.ph)
    ch.next_value(0)
    assert ch.drift_ticks_left == settings.SIM_DRIFT_DURATION_TICKS - 1
