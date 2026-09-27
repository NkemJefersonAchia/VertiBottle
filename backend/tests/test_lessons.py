"""Tests for the lessons and visits log."""

from datetime import timedelta

from app.models import utcnow
from tests.conftest import auth, get_site


def _url(db, site="GSS Maroua"):
    """The site's lessons address."""
    return f"/api/v1/sites/{get_site(db, site).id}/lessons"


def _log(client, db, headers, days_ago=0, **extra):
    """Log a lesson on pH for 30 learners."""
    body = {"topic": "Why pH matters", "learners": 30, "group_name": "Form 2B",
            "held_on": str(utcnow().date() - timedelta(days=days_ago)), **extra}
    return client.post(_url(db), json=body, headers=headers)


def test_log_a_lesson(client, school_op_token, admin_token, seeded_db):
    """The day defaults to today, and the lesson is audited."""
    res = client.post(_url(seeded_db), json={"topic": "Seeds", "learners": 25},
                      headers=auth(school_op_token))
    assert res.status_code == 201 and res.json()["held_on"] == str(utcnow().date())
    (entry,) = client.get("/api/v1/admin/audit?action=lesson_logged",
                          headers=auth(admin_token)).json()
    assert entry["detail"] == "GSS Maroua Bottle Farm: Seeds (25 learners)"


def test_lesson_validation(client, school_op_token, seeded_db):
    """Nobody attending, and a date to come, are mistakes."""
    h = auth(school_op_token)
    assert _log(client, seeded_db, h, learners=0).status_code == 422
    assert _log(client, seeded_db, h, days_ago=-5).status_code == 422


def test_lessons_are_listed_newest_first(client, school_op_token, seeded_db):
    """Ordered by the day held, not the day typed in."""
    h = auth(school_op_token)
    for days in (9, 1, 4):
        _log(client, seeded_db, h, days_ago=days, topic=f"{days} days ago")
    topics = [x["topic"] for x in client.get(_url(seeded_db), headers=h).json()]
    assert topics == ["1 days ago", "4 days ago", "9 days ago"]


def test_delete_a_lesson(client, school_op_token, admin_token, seeded_db):
    """A lesson is deleted once, and only through its own site."""
    h = auth(school_op_token)
    lesson = _log(client, seeded_db, h).json()["id"]
    wrong = f"{_url(seeded_db, 'Makabay')}/{lesson}"
    assert client.delete(wrong, headers=auth(admin_token)).status_code == 404
    assert client.delete(f"{_url(seeded_db)}/{lesson}", headers=h).status_code == 204
    assert client.delete(f"{_url(seeded_db)}/{lesson}", headers=h).status_code == 404


def test_monthly_report_counts_lessons(client, school_op_token, seeded_db):
    """Lessons inside the month are counted, with everyone who attended."""
    h = auth(school_op_token)
    _log(client, seeded_db, h, held_on="2026-09-03", learners=30)
    _log(client, seeded_db, h, held_on="2026-09-30", learners=12)
    _log(client, seeded_db, h, held_on="2026-10-01", learners=99)
    site = get_site(seeded_db, "GSS Maroua")
    r = client.get(f"/api/v1/sites/{site.id}/report?month=2026-09", headers=h).json()
    assert (r["lessons"], r["learners"]) == (2, 42)


def test_report_csv_has_learners(client, school_op_token, seeded_db):
    """The download carries the same lesson figures."""
    h = auth(school_op_token)
    _log(client, seeded_db, h, held_on="2026-09-03", learners=30)
    site = get_site(seeded_db, "GSS Maroua")
    text = client.get(f"/api/v1/sites/{site.id}/report.csv?month=2026-09", headers=h).text
    assert "lessons,1" in text and "learners,30" in text


def test_network_report_adds_up_learners(client, school_op_token, admin_token, seeded_db):
    """Learners are totalled across the organisation's sites."""
    _log(client, seeded_db, auth(school_op_token), held_on="2026-09-03", learners=30)
    client.post(_url(seeded_db, "Makabay"), headers=auth(admin_token),
                json={"topic": "Bottle towers", "learners": 15, "held_on": "2026-09-10"})
    r = client.get("/api/v1/report?month=2026-09", headers=auth(admin_token)).json()
    assert (r["totals"]["lessons"], r["totals"]["learners"]) == (2, 45)


def test_other_organisation_sees_no_lessons(client, school_op_token, other_org, seeded_db):
    """Another organisation can neither read nor add lessons."""
    from tests.conftest import login
    _log(client, seeded_db, auth(school_op_token))
    other = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=other).status_code == 404
    assert _log(client, seeded_db, other).status_code == 404
