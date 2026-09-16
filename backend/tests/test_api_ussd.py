"""Black-box tests for the USSD interface (FR 6), asserting the SRS
constraints from the outside: menu tree, 182-char screens, three-press
acknowledgement, language handling, SIM-number binding."""

import pytest

from app.models import AlertState, Parameter
from app.simulator import Simulator
from tests.conftest import get_site, get_user, make_alert

CB_PHONE = "+237650000002"     # cb_op, French, site: Femmes de Makabay
SCHOOL_PHONE = "+237650000001"  # school_op, English, site: GSS Maroua


def dial(client, phone, text=""):
    """Send a USSD request and check the screen fits the 182-character limit."""
    res = client.post("/api/v1/ussd", json={"phone": phone, "text": text})
    assert res.status_code == 200
    body = res.json()
    # SRS 2.5: every screen must fit the MNO's 182-character limit.
    assert len(body["message"]) <= 182
    return body


def test_unregistered_number_is_refused(client):
    """A phone not on any account is told it is not registered."""
    body = dial(client, "+237600000000")
    assert body["end"] is True
    assert "not registered" in body["message"]


def test_menu_matches_srs_tree_in_operator_language(client):
    """The USSD menu has every option, in the operator's language."""
    body = dial(client, CB_PHONE)
    assert body["end"] is False
    for item in ("1.", "2.", "3.", "4.", "0."):
        assert item in body["message"]
    assert "Releve du jour" in body["message"]  # cb_op is French

    body_en = dial(client, SCHOOL_PHONE)
    assert "Today's reading" in body_en["message"]


def test_exit_option(client):
    """0 ends the session."""
    body = dial(client, CB_PHONE, "0")
    assert body["end"] is True


def test_todays_reading(client, seeded_db):
    """Option 1 shows the site's latest readings."""
    Simulator().step(seeded_db)
    seeded_db.commit()
    body = dial(client, SCHOOL_PHONE, "1")
    assert body["end"] is True
    assert "pH" in body["message"]
    assert "GSS Maroua" in body["message"]


def test_current_alerts_when_none(client):
    """Option 2 says there are no alerts when there are none."""
    body = dial(client, CB_PHONE, "2")
    assert body["end"] is True
    assert "Aucune alerte" in body["message"]


def test_current_alerts_lists_active(client, seeded_db):
    """Option 2 lists open alerts with parameter names in the operator's language."""
    site = get_site(seeded_db, "Makabay")
    make_alert(seeded_db, site, parameter=Parameter.ec, trigger_value=2500)
    body = dial(client, CB_PHONE, "2")
    assert "1." in body["message"]
    assert "CE" in body["message"]  # EC in French


def test_acknowledge_in_three_presses(client, seeded_db):
    """NFR 4.2 / FR 6.2: dial, '3', alert number — done."""
    site = get_site(seeded_db, "Makabay")
    alert = make_alert(seeded_db, site)

    step1 = dial(client, CB_PHONE)          # press 0: dial the shortcode
    assert step1["end"] is False
    step2 = dial(client, CB_PHONE, "3")     # press 1: choose "acknowledge"
    assert step2["end"] is False
    assert "1." in step2["message"]
    step3 = dial(client, CB_PHONE, "3*1")   # press 2: pick the alert
    assert step3["end"] is True
    assert "confirmee" in step3["message"]

    seeded_db.expire_all()
    assert seeded_db.get(type(alert), alert.id).state is AlertState.acknowledged


def test_acknowledge_records_operator_in_audit(client, seeded_db):
    """Acknowledging over USSD is audited under the operator, marked as USSD."""
    from app.models import AuditLog

    make_alert(seeded_db, get_site(seeded_db, "Makabay"))
    dial(client, CB_PHONE, "3*1")
    entry = seeded_db.query(AuditLog).filter_by(action="alert_acknowledged").one()
    assert entry.actor == "cb_op"
    assert "USSD" in entry.detail


def test_acknowledge_only_notification_sent_alerts(client, seeded_db):
    """Watch-state alerts are not yet acknowledgeable; menu must say none."""
    make_alert(seeded_db, get_site(seeded_db, "Makabay"), state=AlertState.watch)
    body = dial(client, CB_PHONE, "3")
    assert body["end"] is True
    assert "Aucune alerte" in body["message"]


def test_acknowledge_bad_index_fails_gracefully(client, seeded_db):
    """Acknowledging an alert number that does not exist ends with a message, not an error."""
    make_alert(seeded_db, get_site(seeded_db, "Makabay"))
    body = dial(client, CB_PHONE, "3*9")
    assert body["end"] is True
    assert "Impossible" in body["message"]


def test_language_change_persists(client, seeded_db):
    """Changing language over USSD is saved and used for later menus."""
    body = dial(client, CB_PHONE, "4")
    assert body["end"] is False
    body = dial(client, CB_PHONE, "4*1")  # switch to English
    assert "English" in body["message"]
    seeded_db.expire_all()
    assert get_user(seeded_db, "cb_op").language == "en"
    # Menus now come up in English.
    assert "Today's reading" in dial(client, CB_PHONE)["message"]


def test_language_invalid_choice(client):
    """An unknown language choice ends the session."""
    body = dial(client, CB_PHONE, "4*7")
    assert body["end"] is True


def test_invalid_menu_choice(client):
    """An unknown menu choice ends the session."""
    body = dial(client, CB_PHONE, "8")
    assert body["end"] is True


def test_operator_without_site_gets_no_site_message(client, seeded_db):
    """An operator with no site gets an ending message for the site options."""
    op = get_user(seeded_db, "cb_op")
    op.site_id = None
    seeded_db.commit()
    for choice in ("1", "2", "3"):
        body = dial(client, CB_PHONE, choice)
        assert body["end"] is True


@pytest.mark.parametrize("choice", ["", "1", "2", "3", "4", "0"])
def test_every_screen_fits_182_chars_with_data(client, seeded_db, choice):
    """Run the whole tree with live readings and several alerts stacked up —
    the length cap must hold on the busiest screens, not just the menu."""
    sim = Simulator()
    for _ in range(2):
        sim.step(seeded_db)
    site = get_site(seeded_db, "Makabay")
    for i, param in enumerate([Parameter.ph, Parameter.ec, Parameter.humidity,
                               Parameter.light, Parameter.water_level]):
        make_alert(seeded_db, site, parameter=param, trigger_value=1 + i)
    seeded_db.commit()
    dial(client, CB_PHONE, choice)  # dial() asserts the 182-char cap


def test_non_keypad_input_is_rejected(client):
    """Anything but keypad digits and * is a 422."""
    res = client.post("/api/v1/ussd", json={"phone": SCHOOL_PHONE, "text": "1*<script>"})
    assert res.status_code == 422


def test_overlong_session_input_is_rejected(client):
    """Overlong session input is a 422."""
    res = client.post("/api/v1/ussd", json={"phone": SCHOOL_PHONE, "text": "1*" * 100})
    assert res.status_code == 422


def test_acknowledge_number_zero_is_refused(client, seeded_db):
    """Alert number 0 is refused instead of acknowledging the last alert."""
    from app.models import Alert
    site = get_site(seeded_db, "Makabay")
    alert = make_alert(seeded_db, site)
    body = dial(client, CB_PHONE, "3*0")
    assert body["end"] is True and "Impossible" in body["message"]
    seeded_db.expire_all()
    assert seeded_db.get(Alert, alert.id).state is AlertState.notification_sent


def test_acknowledge_lists_alerts_to_choose_from(client, seeded_db):
    """Option 3 alone lists the alerts that can be acknowledged and waits for a number."""
    make_alert(seeded_db, get_site(seeded_db, "Makabay"), parameter=Parameter.ec,
               trigger_value=2500)
    body = dial(client, CB_PHONE, "3")
    assert body["end"] is False and "1. CE 2500" in body["message"]


def test_acknowledge_with_no_alerts(client, seeded_db):
    """Option 3 with nothing to acknowledge says so and ends."""
    body = dial(client, CB_PHONE, "3")
    assert body["end"] is True and "Aucune alerte" in body["message"]


def test_watches_cannot_be_acknowledged_over_ussd(client, seeded_db):
    """Watches are not offered for acknowledgement."""
    make_alert(seeded_db, get_site(seeded_db, "Makabay"), state=AlertState.watch)
    body = dial(client, CB_PHONE, "3")
    assert "Aucune alerte" in body["message"]


def test_out_of_band_reading_is_flagged(client, seeded_db):
    """A reading outside its band is marked with ! on the readings screen."""
    from app.models import Reading
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Reading(site_id=site.id, node_id=site.sensor_node.id,
                          parameter=Parameter.ph, value=4.2))
    seeded_db.commit()
    assert "pH: 4.2 !" in dial(client, SCHOOL_PHONE, "1")["message"]


def test_ussd_views_are_audited(client, seeded_db):
    """Viewing readings and alerts over USSD is audited under the operator."""
    from app.models import AuditLog
    dial(client, CB_PHONE, "1")
    dial(client, CB_PHONE, "2")
    actions = {(e.actor, e.action) for e in seeded_db.query(AuditLog).all()}
    assert {("cb_op", "ussd_view_readings"), ("cb_op", "ussd_view_alerts")} <= actions


def test_deactivated_operator_is_not_recognised(client, seeded_db):
    """A deactivated operator's phone is treated as unregistered."""
    get_user(seeded_db, "cb_op").active = False
    seeded_db.commit()
    assert "not registered" in dial(client, CB_PHONE)["message"]


def test_alert_list_shows_at_most_four(client, seeded_db):
    """At most four alerts fit on one screen."""
    site = get_site(seeded_db, "Makabay")
    for p in (Parameter.ph, Parameter.ec, Parameter.water_temp, Parameter.air_temp,
              Parameter.humidity):
        make_alert(seeded_db, site, parameter=p, trigger_value=1)
    body = dial(client, CB_PHONE, "2")
    assert "4." in body["message"] and "5." not in body["message"]


def test_language_change_to_french(client, seeded_db):
    """Choosing 2 switches the operator to French."""
    dial(client, SCHOOL_PHONE, "4*2")
    seeded_db.expire_all()
    assert get_user(seeded_db, "school_op").language == "fr"
    assert "Releve du jour" in dial(client, SCHOOL_PHONE)["message"]


def test_empty_keypresses_are_ignored(client, seeded_db):
    """Stray separators like "**" are ignored, so "*0" still exits."""
    assert dial(client, CB_PHONE, "*0")["end"] is True
