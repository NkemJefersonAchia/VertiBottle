"""Tests for the equipment register."""

from datetime import timedelta

from app.models import Equipment, utcnow
from tests.conftest import auth, get_site


def test_service_is_due_on_the_day():
    """A service every 30 days is due on day 30, not on day 29."""
    today = utcnow().date()
    item = Equipment(status="working", service_every_days=30)
    item.serviced_on = today - timedelta(days=29)
    assert not item.service_due
    item.serviced_on = today - timedelta(days=30)
    assert item.service_due and item.next_service_on == today


def test_no_interval_or_retired_is_never_due():
    """A tool without a service interval, and anything retired, never asks for attention."""
    long_ago = utcnow().date() - timedelta(days=900)
    assert not Equipment(status="working", serviced_on=long_ago).service_due
    assert not Equipment(status="retired", serviced_on=long_ago, service_every_days=30).service_due


def _url(db, site="GSS Maroua"):
    """The site's equipment address."""
    return f"/api/v1/sites/{get_site(db, site).id}/equipment"


def _add(client, db, headers, **extra):
    """Register a pump serviced every 30 days; returns its address."""
    body = {"name": "Main pump", "kind": "pump", "service_every_days": 30, **extra}
    res = client.post(_url(db), json=body, headers=headers)
    assert res.status_code == 201, res.text
    return f"{_url(db)}/{res.json()['id']}"


def _days_ago(n):
    """The date n days ago, as the API takes it."""
    return str(utcnow().date() - timedelta(days=n))


def test_add_equipment(client, school_op_token, seeded_db):
    """New equipment is working, and its first service counts from today."""
    res = client.post(_url(seeded_db), headers=auth(school_op_token),
                      json={"name": "Main pump", "kind": "pump", "service_every_days": 30})
    item = res.json()
    assert res.status_code == 201
    assert (item["status"], item["service_due"]) == ("working", False)
    assert item["next_service_on"] == str(utcnow().date() + timedelta(days=30))


def test_most_urgent_comes_first(client, school_op_token, seeded_db):
    """The longest overdue service is on top; things without a service are at the bottom."""
    h = auth(school_op_token)
    _add(client, seeded_db, h, name="spade", kind="tool", service_every_days=None)
    _add(client, seeded_db, h, name="new")
    _add(client, seeded_db, h, name="old", serviced_on=_days_ago(90))
    items = client.get(_url(seeded_db), headers=h).json()
    assert [(i["name"], i["service_due"]) for i in items] == [
        ("old", True), ("new", False), ("spade", False)]


def test_last_service_cannot_be_in_the_future(client, school_op_token, seeded_db):
    """A mistyped year would otherwise hide the pump for a long time."""
    res = client.post(_url(seeded_db), headers=auth(school_op_token),
                      json={"name": "Pump", "kind": "pump", "serviced_on": "2999-01-01"})
    assert res.status_code == 422


def _audited(client, token, action):
    """The details logged for an action, newest first."""
    res = client.get(f"/api/v1/admin/audit?action={action}", headers=auth(token))
    return [e["detail"] for e in res.json()]


def test_adding_is_audited(client, school_op_token, admin_token, seeded_db):
    """Adding equipment leaves an audit entry."""
    _add(client, seeded_db, auth(school_op_token))
    assert _audited(client, admin_token, "equipment_added") == [
        "GSS Maroua Bottle Farm: Main pump"]


def _service(client, item, headers, **body):
    """Record a service on the item."""
    return client.post(f"{item}/services", json={"work": "cleaned", **body}, headers=headers)


def test_service_resets_the_clock(client, school_op_token, seeded_db):
    """An overdue pump is no longer due once serviced."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h, serviced_on=_days_ago(90))
    assert client.get(_url(seeded_db), headers=h).json()[0]["service_due"]
    out = _service(client, item, h).json()
    assert not out["service_due"] and out["serviced_on"] == _days_ago(0)


def test_old_service_does_not_turn_the_clock_back(client, school_op_token, seeded_db):
    """Filling in last year's paperwork must not make the pump overdue."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h, serviced_on=_days_ago(5))
    out = _service(client, item, h, done_on=_days_ago(200)).json()
    assert out["serviced_on"] == _days_ago(5) and not out["service_due"]


def test_service_history_is_newest_first(client, school_op_token, seeded_db):
    """The history is ordered by the day of the work, not the day it was typed in."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h)
    _service(client, item, h, work="new seal", done_on=_days_ago(1))
    _service(client, item, h, work="first clean", done_on=_days_ago(40))
    rows = client.get(f"{item}/services", headers=h).json()
    assert [r["work"] for r in rows] == ["new seal", "first clean"]


def test_service_cost_reaches_the_accounts(client, school_op_token, seeded_db):
    """A paid repair shows under equipment costs; a free one adds nothing."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h)
    _service(client, item, h, work="new seal", cost=3500)
    _service(client, item, h)
    costs = client.get(_url(seeded_db).replace("/equipment", "/costs"), headers=h).json()
    assert [(c["category"], c["amount"], c["note"]) for c in costs] == [
        ("equipment", 3500, "Main pump: new seal")]


def test_service_is_audited(client, school_op_token, admin_token, seeded_db):
    """The audit entry says what was done to what."""
    h = auth(school_op_token)
    _service(client, _add(client, seeded_db, h), h)
    assert _audited(client, admin_token, "equipment_serviced") == ["Main pump: cleaned"]


def _break(client, item, headers):
    """Report the item as leaking."""
    return client.post(f"{item}/broken", json={"fault": "leaking"}, headers=headers)


def test_broken_goes_to_the_top(client, school_op_token, seeded_db):
    """A broken pump matters more than an overdue service."""
    h = auth(school_op_token)
    _add(client, seeded_db, h, name="overdue", serviced_on=_days_ago(90))
    out = _break(client, _add(client, seeded_db, h, name="broken"), h).json()
    assert (out["status"], out["fault"]) == ("broken", "leaking")
    assert client.get(_url(seeded_db), headers=h).json()[0]["name"] == "broken"


def test_repair_clears_the_fault(client, school_op_token, seeded_db):
    """Recording the repair is enough; there is no second button to remember."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h)
    _break(client, item, h)
    out = _service(client, item, h, work="replaced hose").json()
    assert (out["status"], out["fault"]) == ("working", None)


def test_old_paperwork_does_not_mend_a_broken_pump(client, school_op_token, seeded_db):
    """A service from before the last one cannot be the repair."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h, serviced_on=_days_ago(5))
    _break(client, item, h)
    assert _service(client, item, h, done_on=_days_ago(60)).json()["status"] == "broken"


def test_retired_equipment_is_hidden_but_kept(client, school_op_token, seeded_db):
    """A retired pump leaves the list, and is still there for anyone who asks."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h)
    _service(client, item, h)
    assert client.post(f"{item}/retire", headers=h).json()["next_service_on"] is None
    assert client.get(_url(seeded_db), headers=h).json() == []
    assert len(client.get(f"{_url(seeded_db)}?include_retired=true", headers=h).json()) == 1
    assert len(client.get(f"{item}/services", headers=h).json()) == 1


def test_retired_equipment_takes_no_work(client, school_op_token, seeded_db):
    """Retiring is final: no service, fault or second retirement."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h)
    client.post(f"{item}/retire", headers=h)
    assert _service(client, item, h).status_code == 409
    assert _break(client, item, h).status_code == 409
    assert client.post(f"{item}/retire", headers=h).status_code == 409


def test_change_the_service_interval(client, school_op_token, seeded_db):
    """The due date moves with the interval; null stops it; other fields are untouched."""
    h = auth(school_op_token)
    item = _add(client, seeded_db, h, serviced_on=_days_ago(20))
    out = client.patch(item, json={"service_every_days": 10}, headers=h).json()
    assert out["service_due"] and out["name"] == "Main pump"
    out = client.patch(item, json={"service_every_days": None}, headers=h).json()
    assert out["next_service_on"] is None
    assert client.patch(item, json={"name": None}, headers=h).status_code == 422


def test_equipment_is_private_to_the_site(client, school_op_token, admin_token, other_org,
                                          seeded_db):
    """Other organisations get a 404, and so does the right item under the wrong site."""
    from tests.conftest import login
    item = _add(client, seeded_db, auth(school_op_token))
    other = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=other).status_code == 404
    assert _service(client, item, other).status_code == 404
    wrong = f"{_url(seeded_db, 'Makabay')}/{item.rsplit('/', 1)[1]}"
    assert _service(client, wrong, auth(admin_token)).status_code == 404
