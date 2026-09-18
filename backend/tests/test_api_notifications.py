"""Black-box tests for the banner feed and the admin outbox."""

from app import notifier
from app.models import AlertState
from tests.conftest import auth, get_site, login, make_alert


def _dispatch(db, site_fragment="GSS Maroua"):
    """Raise an alert at the site and send its notifications."""
    site = get_site(db, site_fragment)
    alert = make_alert(db, site, state=AlertState.alert_raised)
    notifier.dispatch(db, alert, site)
    db.commit()
    return alert


def test_operator_sees_own_banner(client, school_op_token, seeded_db):
    """An operator sees the dashboard banner for an alert at their site."""
    _dispatch(seeded_db)
    res = client.get("/api/v1/notifications", headers=auth(school_op_token))
    notes = res.json()
    assert len(notes) == 1
    assert notes[0]["channel"] == "dashboard"
    assert notes[0]["read"] is False


def test_banner_carries_structured_facts_for_client_side_i18n(client, school_op_token, seeded_db):
    """The dashboard composes banner text in the viewer's UI language, so
    the feed must include the alert facts, not just the frozen message
    (regression: coordinators saw mixed-language banners)."""
    _dispatch(seeded_db)
    note = client.get("/api/v1/notifications", headers=auth(school_op_token)).json()[0]
    assert note["site_name"] == "GSS Maroua Bottle Farm"
    assert note["parameter"] == "ph"
    assert note["trigger_value"] == 4.8
    assert note["band_min"] == 5.5 and note["band_max"] == 6.5


def test_operator_does_not_see_other_sites_banners(client, school_op_token, seeded_db):
    """An operator does not see banners for other sites."""
    _dispatch(seeded_db, "Makabay")
    res = client.get("/api/v1/notifications", headers=auth(school_op_token))
    assert res.json() == []


def test_coordinator_sees_all_banners(client, coordinator_token, seeded_db):
    """A coordinator sees banners from every site."""
    _dispatch(seeded_db, "GSS Maroua")
    _dispatch(seeded_db, "Makabay")
    res = client.get("/api/v1/notifications", headers=auth(coordinator_token))
    assert len(res.json()) == 2


def test_mark_read_removes_from_unread_feed(client, school_op_token, seeded_db):
    """A banner marked read leaves the unread feed."""
    _dispatch(seeded_db)
    note = client.get("/api/v1/notifications", headers=auth(school_op_token)).json()[0]
    res = client.post(f"/api/v1/notifications/{note['id']}/read",
                      headers=auth(school_op_token))
    assert res.status_code == 204
    assert client.get("/api/v1/notifications", headers=auth(school_op_token)).json() == []
    # Still visible with unread_only=false (history isn't lost).
    all_notes = client.get("/api/v1/notifications?unread_only=false",
                           headers=auth(school_op_token)).json()
    assert len(all_notes) == 1 and all_notes[0]["read"] is True


def test_operator_cannot_mark_someone_elses_banner_read(client, seeded_db):
    """An operator cannot dismiss another operator's banner."""
    _dispatch(seeded_db, "Makabay")  # addressed to cb_op only
    cb_token = login(client, "cb_op")
    note = client.get("/api/v1/notifications", headers=auth(cb_token)).json()[0]
    other = login(client, "school_op")
    res = client.post(f"/api/v1/notifications/{note['id']}/read", headers=auth(other))
    assert res.status_code == 404
    # Still unread for its real recipient.
    assert len(client.get("/api/v1/notifications", headers=auth(cb_token)).json()) == 1


def test_coordinator_can_mark_any_banner_read(client, coordinator_token, seeded_db):
    """A coordinator can dismiss any banner."""
    _dispatch(seeded_db, "Makabay")
    note = client.get("/api/v1/notifications", headers=auth(coordinator_token)).json()[0]
    res = client.post(f"/api/v1/notifications/{note['id']}/read",
                      headers=auth(coordinator_token))
    assert res.status_code == 204


def test_mark_read_unknown_is_404(client, school_op_token):
    """Dismissing a banner that does not exist is a 404."""
    assert client.post("/api/v1/notifications/nope/read",
                       headers=auth(school_op_token)).status_code == 404


def test_outbox_shows_simulated_sends_with_content(client, admin_token, seeded_db):
    """The 'would have sent' log: full message text per channel."""
    _dispatch(seeded_db)
    res = client.get("/api/v1/notifications/outbox", headers=auth(admin_token))
    assert res.status_code == 200
    by_channel = {n["channel"]: n for n in res.json()}
    assert set(by_channel) == {"dashboard", "email", "sms", "ussd"}
    assert by_channel["sms"]["status"] == "simulated"
    assert "VertiBottle ALERT" in by_channel["sms"]["message"]


def test_outbox_channel_filter(client, admin_token, seeded_db):
    """The outbox can be filtered to one channel."""
    _dispatch(seeded_db)
    res = client.get("/api/v1/notifications/outbox?channel=sms", headers=auth(admin_token))
    assert all(n["channel"] == "sms" for n in res.json())
    assert len(res.json()) == 1


def test_outbox_pages_without_overlap(client, admin_token, seeded_db):
    """Outbox pages do not overlap."""
    _dispatch(seeded_db)  # one operator with e-mail + phone -> 4 sends
    h = auth(admin_token)
    first = client.get("/api/v1/notifications/outbox?limit=2", headers=h).json()
    second = client.get("/api/v1/notifications/outbox?limit=2&offset=2", headers=h).json()
    assert len(first) == 2 and len(second) == 2
    assert {n["id"] for n in first}.isdisjoint({n["id"] for n in second})


def test_banner_feed_limit_is_bounded(client, school_op_token):
    """The banner feed allows up to 200 at a time."""
    h = auth(school_op_token)
    assert client.get("/api/v1/notifications?limit=200", headers=h).status_code == 200
    assert client.get("/api/v1/notifications?limit=201", headers=h).status_code == 422


def test_outbox_is_admin_only(client, coordinator_token, school_op_token):
    """Only admins may read the outbox."""
    for token in (coordinator_token, school_op_token):
        assert client.get("/api/v1/notifications/outbox",
                          headers=auth(token)).status_code == 403


# --- organisation isolation ---

def test_staff_feeds_and_outbox_stay_inside_their_organisation(client, other_org, seeded_db):
    """Staff feeds and the outbox show only their organisation's notifications."""
    _dispatch(seeded_db, "GSS Maroua")
    other_alert = make_alert(seeded_db, get_site(seeded_db, "Other Co"),
                             state=AlertState.alert_raised)
    notifier.dispatch(seeded_db, other_alert, get_site(seeded_db, "Other Co"))
    seeded_db.commit()

    pilot_feed = client.get("/api/v1/notifications",
                            headers=auth(login(client, "coordinator"))).json()
    other_feed = client.get("/api/v1/notifications",
                            headers=auth(login(client, "other_coord"))).json()
    assert {n["site_name"] for n in pilot_feed} == {"GSS Maroua Bottle Farm"}
    assert {n["site_name"] for n in other_feed} == {"Other Co Greenhouse"}

    outbox = client.get("/api/v1/notifications/outbox",
                        headers=auth(login(client, "other_admin"))).json()
    assert outbox and all(n["site_name"] == "Other Co Greenhouse" for n in outbox)


def test_cannot_mark_another_organisations_banner_read(client, other_org, seeded_db):
    """Another organisation's banner cannot be dismissed."""
    _dispatch(seeded_db, "GSS Maroua")
    note = client.get("/api/v1/notifications",
                      headers=auth(login(client, "coordinator"))).json()[0]
    res = client.post(f"/api/v1/notifications/{note['id']}/read",
                      headers=auth(login(client, "other_coord")))
    assert res.status_code == 404


def test_read_banners_are_shown_on_request(client, school_op_token, seeded_db):
    """unread_only=false includes banners already dismissed."""
    _dispatch(seeded_db)
    h = auth(school_op_token)
    note = client.get("/api/v1/notifications", headers=h).json()[0]
    client.post(f"/api/v1/notifications/{note['id']}/read", headers=h)
    (again,) = client.get("/api/v1/notifications?unread_only=false", headers=h).json()
    assert again["id"] == note["id"] and again["read"] is True


def test_marking_read_twice_is_fine(client, school_op_token, seeded_db):
    """Dismissing an already dismissed banner succeeds again."""
    _dispatch(seeded_db)
    h = auth(school_op_token)
    note = client.get("/api/v1/notifications", headers=h).json()[0]
    for _ in range(2):
        assert client.post(f"/api/v1/notifications/{note['id']}/read",
                           headers=h).status_code == 204


def test_outbox_rejects_unknown_channels(client, admin_token):
    """Filtering the outbox by a channel that does not exist is a 422."""
    assert client.get("/api/v1/notifications/outbox?channel=pigeon",
                      headers=auth(admin_token)).status_code == 422
