"""Tests for the work log."""

from datetime import timedelta

from app.models import utcnow
from tests.conftest import auth, get_site


def _url(db, site="GSS Maroua"):
    """The site's work log address."""
    return f"/api/v1/sites/{get_site(db, site).id}/work"


def _log(client, db, headers, days_ago=0, **extra):
    """Log three hours of harvesting by Awa."""
    body = {"worker": "Awa", "job": "harvest", "hours": 3,
            "worked_on": str(utcnow().date() - timedelta(days=days_ago)), **extra}
    return client.post(_url(db), json=body, headers=headers)


def test_log_work(client, school_op_token, seeded_db):
    """The day defaults to today."""
    res = client.post(_url(seeded_db), json={"worker": "Awa", "job": "planting", "hours": 2.5},
                      headers=auth(school_op_token))
    assert res.status_code == 201
    assert (res.json()["hours"], res.json()["worked_on"]) == (2.5, str(utcnow().date()))


def test_a_day_has_24_hours(client, school_op_token, seeded_db):
    """Zero hours and more than a day are typing mistakes."""
    h = auth(school_op_token)
    assert _log(client, seeded_db, h, hours=0).status_code == 422
    assert _log(client, seeded_db, h, hours=25).status_code == 422


def test_work_is_listed_newest_first(client, school_op_token, seeded_db):
    """Entries are ordered by the day worked."""
    h = auth(school_op_token)
    for days in (5, 1, 3):
        _log(client, seeded_db, h, days_ago=days, worker=f"{days} ago")
    rows = client.get(_url(seeded_db), headers=h).json()
    assert [r["worker"] for r in rows] == ["1 ago", "3 ago", "5 ago"]


def test_cannot_log_future_work(client, school_op_token, seeded_db):
    """Hours are logged after they are worked."""
    assert _log(client, seeded_db, auth(school_op_token), days_ago=-5).status_code == 422


def test_pay_reaches_the_accounts(client, school_op_token, seeded_db):
    """Paid work shows under labour costs; family help adds none."""
    h = auth(school_op_token)
    _log(client, seeded_db, h, pay=1500)
    _log(client, seeded_db, h)
    costs = client.get(_url(seeded_db).replace("/work", "/costs"), headers=h).json()
    assert [(c["category"], c["amount"], c["note"]) for c in costs] == [
        ("labour", 1500, "Awa: 3 h harvest")]


def test_work_is_audited(client, school_op_token, admin_token, seeded_db):
    """The audit entry says who worked and for how long."""
    _log(client, seeded_db, auth(school_op_token))
    (entry,) = client.get("/api/v1/admin/audit?action=work_logged",
                          headers=auth(admin_token)).json()
    assert entry["detail"] == "GSS Maroua Bottle Farm: Awa, 3 h harvest"


def test_delete_work(client, school_op_token, admin_token, seeded_db):
    """An entry is deleted once, and only through its own site."""
    h = auth(school_op_token)
    entry = _log(client, seeded_db, h).json()["id"]
    wrong = f"{_url(seeded_db, 'Makabay')}/{entry}"
    assert client.delete(wrong, headers=auth(admin_token)).status_code == 404
    assert client.delete(f"{_url(seeded_db)}/{entry}", headers=h).status_code == 204
    assert client.delete(f"{_url(seeded_db)}/{entry}", headers=h).status_code == 404


def test_summary_adds_up_hours(client, school_op_token, seeded_db):
    """Hours are grouped by job and worker; older work is left out."""
    h = auth(school_op_token)
    _log(client, seeded_db, h)
    _log(client, seeded_db, h, job="planting", hours=2)
    _log(client, seeded_db, h, worker="Moussa", hours=1)
    _log(client, seeded_db, h, days_ago=40, hours=8)
    out = client.get(f"{_url(seeded_db)}/summary", headers=h).json()
    assert out["hours"] == 6
    assert out["by_job"] == {"harvest": 4, "planting": 2}
    assert out["by_worker"] == {"Awa": 5, "Moussa": 1}


def test_hours_per_kg(client, school_op_token, seeded_db):
    """Six hours for 12 kg is half an hour per kg; with no harvest there is no figure."""
    from app.models import Harvest
    h = auth(school_op_token)
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.query(Harvest).filter_by(site_id=site.id).delete()
    seeded_db.commit()
    _log(client, seeded_db, h, hours=6)
    assert client.get(f"{_url(seeded_db)}/summary", headers=h).json()["hours_per_kg"] is None
    seeded_db.add(Harvest(site_id=site.id, crop_name="lettuce", quantity_kg=12))
    seeded_db.commit()
    assert client.get(f"{_url(seeded_db)}/summary", headers=h).json()["hours_per_kg"] == 0.5


def test_other_organisation_sees_no_work(client, other_org, seeded_db):
    """Names and hours of workers are not shown to other organisations."""
    from tests.conftest import login
    other = auth(login(client, "other_admin"))
    for path in ("", "/summary"):
        assert client.get(_url(seeded_db) + path, headers=other).status_code == 404
    assert _log(client, seeded_db, other).status_code == 404
