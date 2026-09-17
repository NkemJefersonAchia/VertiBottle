"""Rule engine behaviour against an in-memory SQLite database: the
Watch-on-first / Alert-on-second escalation and the recovery paths."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import rule_engine
from app.models import (
    AlertState,
    Base,
    Channel,
    CropProfile,
    Organisation,
    Parameter,
    Reading,
    Role,
    SensorNode,
    Site,
    SiteType,
    User,
)


@pytest.fixture
def db():
    """A bare in-memory database for the rule engine tests."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def site(db):
    """A lettuce site with one node."""
    crop = CropProfile(
        crop_name="lettuce",
        ph_min=5.5, ph_max=6.5, ec_min=800, ec_max=1200,
        water_temp_min=18, water_temp_max=26, air_temp_min=15, air_temp_max=28,
        humidity_min=50, humidity_max=80, water_level_min=10, water_level_max=30,
        light_min=10000, light_max=40000,
    )
    org = Organisation(name="Test Org")
    s = Site(name="Test Farm", site_type=SiteType.school, location="Maroua",
             crop_profile=crop, organisation=org)
    node = SensorNode(site=s)
    op = User(username="op", password_hash="x", name="Op", organisation=org,
              role=Role.school_operator, site=s, email="op@x.example",
              phone="+237000", language="en", preferred_channel=Channel.email)
    db.add_all([crop, s, node, op])
    db.commit()
    return s


def reading(db, site, value, param=Parameter.ph):
    """Store a reading at the site and return it."""
    r = Reading(site_id=site.id, node_id=site.sensor_node.id, parameter=param, value=value)
    db.add(r)
    db.flush()
    return r


def test_in_band_reading_creates_nothing(db, site):
    """An in-band reading with no open alert does nothing."""
    assert rule_engine.evaluate(db, reading(db, site, 6.0), site) is None


def test_first_out_of_band_creates_watch(db, site):
    """The first out-of-band reading only starts a watch."""
    alert = rule_engine.evaluate(db, reading(db, site, 4.8), site)
    assert alert.state is AlertState.watch


def test_second_out_of_band_raises_and_notifies(db, site):
    """A second out-of-band reading raises the alert and notifies."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    alert = rule_engine.evaluate(db, reading(db, site, 4.7), site)
    # Raised then immediately dispatched -> Notification Sent.
    assert alert.state is AlertState.notification_sent
    assert alert.notified_at is not None
    # Dashboard banner + email + SMS + USSD for an operator with all contacts.
    channels = {n.channel for n in alert.notifications}
    assert Channel.dashboard in channels
    assert Channel.email in channels


def test_spike_recovers_in_watch(db, site):
    """A single spike that recovers on the next reading is closed quietly."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    alert = rule_engine.evaluate(db, reading(db, site, 6.0), site)
    assert alert.state is AlertState.closed
    assert alert.close_reason == "recovered_in_watch"


def test_recovery_after_ack_resolves(db, site):
    """Recovery after acknowledgement resolves the alert."""
    from app.state_machine import transition

    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    alert = rule_engine.evaluate(db, reading(db, site, 4.7), site)
    transition(alert, AlertState.acknowledged)
    alert = rule_engine.evaluate(db, reading(db, site, 6.0), site)
    assert alert.state is AlertState.resolved


def test_in_band_does_not_silence_unacknowledged_alert(db, site):
    """Recovery alone does not clear an alert nobody has acknowledged."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    rule_engine.evaluate(db, reading(db, site, 4.7), site)
    alert = rule_engine.evaluate(db, reading(db, site, 6.0), site)
    # Still awaiting a human: recovery alone must not close a sent alert.
    assert alert.state is AlertState.notification_sent


def test_no_duplicate_alert_while_open(db, site):
    """Further bad readings update the open alert rather than opening another."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    a1 = rule_engine.evaluate(db, reading(db, site, 4.7), site)
    a2 = rule_engine.evaluate(db, reading(db, site, 4.6), site)
    assert a1.id == a2.id


def test_parameters_are_independent_channels(db, site):
    """Each parameter has its own alert; EC going out does not escalate a pH watch."""
    rule_engine.evaluate(db, reading(db, site, 4.8, Parameter.ph), site)
    alert = rule_engine.evaluate(db, reading(db, site, 3000, Parameter.ec), site)
    # EC's first excursion is its own Watch, not an escalation of pH's.
    assert alert.state is AlertState.watch
    assert alert.parameter is Parameter.ec


def test_plausibility_ranges_cover_every_crop_band():
    """No built-in crop band may sit outside what a probe can report, or
    readings needed to leave that band would be rejected at ingestion."""
    from app.ingest import PLAUSIBLE
    from app.seed import CROPS

    for crop, bands in CROPS.items():
        for param, (lo, hi) in bands.items():
            plo, phi = PLAUSIBLE[Parameter(param)]
            assert plo <= lo and hi <= phi, (crop, param)


def test_band_edges_are_in_band(db, site):
    """A reading exactly on either edge of the band is healthy."""
    for value in (5.5, 6.5):
        assert rule_engine.evaluate(db, reading(db, site, value), site) is None


def test_watch_records_the_value_and_band(db, site):
    """A new watch stores the reading that started it and the band at that moment."""
    alert = rule_engine.evaluate(db, reading(db, site, 4.8), site)
    assert (alert.trigger_value, alert.band_min, alert.band_max) == (4.8, 5.5, 6.5)


def test_raising_updates_the_trigger_value(db, site):
    """The confirmed alert reports the second reading, not the one that started the watch."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    assert rule_engine.evaluate(db, reading(db, site, 4.6), site).trigger_value == 4.6


def test_watch_sends_no_notifications(db, site):
    """A watch is silent: nothing is sent until the alert is raised."""
    alert = rule_engine.evaluate(db, reading(db, site, 4.8), site)
    db.flush()
    assert alert.notifications == [] and alert.notified_at is None


def test_new_watch_after_a_recovered_spike(db, site):
    """After a spike closes, the next bad reading starts a new watch instead of raising."""
    first = rule_engine.evaluate(db, reading(db, site, 4.8), site)
    rule_engine.evaluate(db, reading(db, site, 6.0), site)
    second = rule_engine.evaluate(db, reading(db, site, 4.8), site)
    assert second.id != first.id and second.state is AlertState.watch


def test_low_then_high_still_raises(db, site):
    """Two bad readings in a row raise the alert even from opposite sides of the band."""
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    alert = rule_engine.evaluate(db, reading(db, site, 7.2), site)
    assert alert.state is AlertState.notification_sent


def test_acknowledged_alert_stays_open_while_out_of_band(db, site):
    """Acknowledging does not resolve an alert while readings are still bad."""
    from app.state_machine import transition
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    alert = rule_engine.evaluate(db, reading(db, site, 4.7), site)
    transition(alert, AlertState.acknowledged)
    again = rule_engine.evaluate(db, reading(db, site, 4.7), site)
    assert again is alert and alert.state is AlertState.acknowledged


def test_escalation_is_audited(db, site):
    """Starting a watch and raising the alert each leave an audit entry."""
    from app.models import AuditLog
    rule_engine.evaluate(db, reading(db, site, 4.8), site)
    rule_engine.evaluate(db, reading(db, site, 4.7), site)
    db.flush()
    actions = [a.action for a in db.query(AuditLog).all()]
    assert actions.count("watch_started") == 1 and actions.count("alert_raised") == 1
