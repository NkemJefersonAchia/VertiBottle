"""Tests for customer orders."""

from datetime import timedelta

from app.models import Order, utcnow
from tests.conftest import auth, get_site


def test_overdue_starts_the_day_after():
    """An order due today still has time, and a delivered one is never overdue."""
    today = utcnow().date()
    assert not Order(status="open", due_on=today).overdue
    assert Order(status="open", due_on=today - timedelta(days=1)).overdue
    assert not Order(status="delivered", due_on=today - timedelta(days=1)).overdue


def _url(db, site="GSS Maroua"):
    """The site's orders address."""
    return f"/api/v1/sites/{get_site(db, site).id}/orders"


def _order(client, db, headers, days=7, **extra):
    """Order 5 kg of lettuce due in some days; returns the order's address."""
    body = {"buyer": "Hotel Sahel", "crop_name": "lettuce", "quantity_kg": 5, "amount": 10000,
            "due_on": str(utcnow().date() + timedelta(days=days)), **extra}
    res = client.post(_url(db), json=body, headers=headers)
    assert res.status_code == 201, res.text
    return f"{_url(db)}/{res.json()['id']}"


def test_take_an_order(client, school_op_token, seeded_db):
    """A new order is open."""
    body = {"buyer": "Hotel Sahel", "crop_name": "lettuce", "quantity_kg": 5, "amount": 10000,
            "due_on": "2099-01-31"}
    res = client.post(_url(seeded_db), json=body, headers=auth(school_op_token))
    assert res.status_code == 201
    order = res.json()
    assert (order["status"], order["due_on"], order["overdue"]) == ("open", "2099-01-31", False)


def test_orders_are_listed_soonest_first(client, school_op_token, seeded_db):
    """What has to leave first is at the top."""
    h = auth(school_op_token)
    for days in (9, 2, 5):
        _order(client, seeded_db, h, days=days, buyer=f"in {days}")
    buyers = [x["buyer"] for x in client.get(_url(seeded_db), headers=h).json()]
    assert buyers == ["in 2", "in 5", "in 9"]


def _audited(client, token, action):
    """The details logged for an action, newest first."""
    res = client.get(f"/api/v1/admin/audit?action={action}", headers=auth(token))
    return [e["detail"] for e in res.json()]


def test_taking_an_order_is_audited(client, school_op_token, admin_token, seeded_db):
    """The audit entry says what was ordered and by whom."""
    _order(client, seeded_db, auth(school_op_token))
    assert _audited(client, admin_token, "order_taken") == [
        "GSS Maroua Bottle Farm: 5 kg lettuce for Hotel Sahel"]


def test_delivery_records_the_sale(client, school_op_token, seeded_db):
    """Delivering closes the order and logs one sale with its buyer, weight and price."""
    h = auth(school_op_token)
    sales_url = _url(seeded_db).replace("/orders", "/sales")
    before = len(client.get(sales_url, headers=h).json())
    out = client.post(f"{_order(client, seeded_db, h)}/deliver", headers=h).json()
    assert out["status"] == "delivered" and out["closed_at"]
    sales = client.get(sales_url, headers=h).json()
    assert len(sales) == before + 1
    assert (sales[0]["buyer"], sales[0]["quantity_kg"], sales[0]["amount"]) == (
        "Hotel Sahel", 5, 10000)


def test_delivering_twice_sells_once(client, school_op_token, seeded_db):
    """A double tap on Delivered must not double the revenue."""
    h = auth(school_op_token)
    order = _order(client, seeded_db, h)
    assert client.post(f"{order}/deliver", headers=h).status_code == 200
    assert client.post(f"{order}/deliver", headers=h).status_code == 409
    sales = client.get(_url(seeded_db).replace("/orders", "/sales"), headers=h).json()
    assert len([x for x in sales if x["buyer"] == "Hotel Sahel"]) == 1


def test_short_delivery(client, school_op_token, seeded_db):
    """The order and the sale both show what was handed over, not what was asked for."""
    h = auth(school_op_token)
    out = client.post(f"{_order(client, seeded_db, h)}/deliver",
                      json={"quantity_kg": 4, "amount": 8000}, headers=h).json()
    sale = client.get(_url(seeded_db).replace("/orders", "/sales"), headers=h).json()[0]
    assert (out["quantity_kg"], out["amount"]) == (4, 8000)
    assert (sale["quantity_kg"], sale["amount"]) == (4, 8000)


def test_delivery_is_audited(client, school_op_token, admin_token, seeded_db):
    """The audit entry has the buyer, the weight and the price."""
    h = auth(school_op_token)
    client.post(f"{_order(client, seeded_db, h)}/deliver", headers=h)
    assert _audited(client, admin_token, "order_delivered") == [
        "5 kg lettuce to Hotel Sahel for 10000 XAF"]


def test_cancelled_order_is_not_sold(client, school_op_token, admin_token, seeded_db):
    """Cancelling closes the order for good, without a sale."""
    h = auth(school_op_token)
    order = _order(client, seeded_db, h)
    assert client.post(f"{order}/cancel", headers=h).json()["status"] == "cancelled"
    assert client.post(f"{order}/deliver", headers=h).status_code == 409
    sales = client.get(_url(seeded_db).replace("/orders", "/sales"), headers=h).json()
    assert not [x for x in sales if x["buyer"] == "Hotel Sahel"]
    assert len(_audited(client, admin_token, "order_cancelled")) == 1


def test_active_filter_lists_open_orders(client, school_op_token, seeded_db):
    """Delivered orders drop off the active list but stay in the full one."""
    h = auth(school_op_token)
    client.post(f"{_order(client, seeded_db, h)}/deliver", headers=h)
    _order(client, seeded_db, h, buyer="Mme Aissatou")
    active = client.get(f"{_url(seeded_db)}?active=true", headers=h).json()
    assert [x["buyer"] for x in active] == ["Mme Aissatou"]
    assert len(client.get(_url(seeded_db), headers=h).json()) == 2


def test_shortfall_lists_open_orders(client, school_op_token, seeded_db):
    """With no okra growing, an okra order is short by all of it; delivered orders are left out."""
    h = auth(school_op_token)
    client.post(f"{_order(client, seeded_db, h)}/deliver", headers=h)
    order = _order(client, seeded_db, h, crop_name="okra", quantity_kg=3)
    rows = client.get(f"{_url(seeded_db)}/shortfall", headers=h).json()
    assert rows == [{"order_id": order.rsplit("/", 1)[1], "short_kg": 3}]


def test_orders_are_private_to_the_organisation(client, school_op_token, admin_token, other_org,
                                                seeded_db):
    """Other organisations get a 404, and so does the right order under the wrong site."""
    from tests.conftest import login
    order = _order(client, seeded_db, auth(school_op_token))
    other = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=other).status_code == 404
    assert client.post(f"{order}/deliver", headers=other).status_code == 404
    wrong = f"{_url(seeded_db, 'Makabay')}/{order.rsplit('/', 1)[1]}"
    assert client.post(f"{wrong}/cancel", headers=auth(admin_token)).status_code == 404
