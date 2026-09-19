"""Tests for the plant issue log."""

from tests.conftest import auth, get_site


def _url(db, fragment="GSS Maroua"):
    """The issue log address of the first site whose name contains the fragment."""
    return f"/api/v1/sites/{get_site(db, fragment).id}/issues"


def test_issue_log_starts_empty(client, school_op_token, seeded_db):
    """A site with nothing recorded has an empty list."""
    res = client.get(_url(seeded_db), headers=auth(school_op_token))
    assert res.status_code == 200 and res.json() == []


APHIDS = {"kind": "pest", "name": "aphids", "severity": 2, "plants_affected": 12}


def test_reported_issue_is_listed(client, school_op_token, seeded_db):
    """A reported issue appears in the list, untreated and unresolved."""
    url, h = _url(seeded_db), auth(school_op_token)
    assert client.post(url, json=APHIDS, headers=h).status_code == 201
    (issue,) = client.get(url, headers=h).json()
    assert issue["name"] == "aphids" and issue["plants_affected"] == 12
    assert issue["treated_at"] is None and issue["resolved_at"] is None


def test_issue_fields_are_checked(client, school_op_token, seeded_db):
    """Unknown kinds, blank names, severities outside 1 to 3 and zero plants are refused."""
    for bad in ({"kind": "ghost"}, {"name": ""}, {"severity": 4}, {"plants_affected": 0}):
        res = client.post(_url(seeded_db), json={**APHIDS, **bad}, headers=auth(school_op_token))
        assert res.status_code == 422, bad


def test_issue_keeps_the_time_it_was_found(client, school_op_token, seeded_db):
    """An entry uploaded later keeps the time it was written down."""
    res = client.post(_url(seeded_db), json={**APHIDS, "found_at": "2026-09-01T07:00:00Z"},
                      headers=auth(school_op_token))
    assert res.json()["found_at"].startswith("2026-09-01T07:00:00")


def test_issue_cannot_be_found_in_the_future(client, school_op_token, seeded_db):
    """A date ahead of the clock is refused."""
    from datetime import timedelta

    from app.models import utcnow
    ahead = (utcnow() + timedelta(days=1)).isoformat()
    res = client.post(_url(seeded_db), json={**APHIDS, "found_at": ahead},
                      headers=auth(school_op_token))
    assert res.status_code == 422


def test_reporting_is_audited(client, school_op_token, admin_token, seeded_db):
    """A report leaves an audit entry naming the problem."""
    client.post(_url(seeded_db), json=APHIDS, headers=auth(school_op_token))
    (entry,) = client.get("/api/v1/admin/audit?action=issue_reported",
                          headers=auth(admin_token)).json()
    assert entry["actor"] == "school_op" and "aphids on 12 plant(s)" in entry["detail"]


def test_other_organisations_cannot_see_or_report(client, other_org, seeded_db):
    """Another organisation gets a 404 for the site's issue log."""
    from tests.conftest import login
    h = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=h).status_code == 404
    assert client.post(_url(seeded_db), json=APHIDS, headers=h).status_code == 404


def _report(client, url, headers, **changes):
    """Report an issue and return its address."""
    return f"{url}/{client.post(url, json={**APHIDS, **changes}, headers=headers).json()['id']}"


def test_treatment_is_recorded(client, school_op_token, seeded_db):
    """Treating an issue stores what was done and when."""
    h = auth(school_op_token)
    issue = _report(client, _url(seeded_db), h)
    res = client.post(f"{issue}/treat", json={"treatment": "neem oil"}, headers=h)
    assert res.json()["treatment"] == "neem oil" and res.json()["treated_at"]


def test_issue_is_only_reachable_through_its_own_site(client, admin_token, seeded_db):
    """An issue at one site is a 404 under another site's address."""
    h = auth(admin_token)
    issue = _report(client, _url(seeded_db), h)
    wrong = f"{_url(seeded_db, 'Makabay')}/{issue.rsplit('/', 1)[1]}"
    assert client.post(f"{wrong}/treat", json={"treatment": "x"}, headers=h).status_code == 404


def test_issue_is_resolved_once(client, school_op_token, seeded_db):
    """Resolving sets the time; resolving again is a 409."""
    h = auth(school_op_token)
    issue = _report(client, _url(seeded_db), h)
    assert client.post(f"{issue}/resolve", headers=h).json()["resolved_at"]
    assert client.post(f"{issue}/resolve", headers=h).status_code == 409


def test_resolved_issue_cannot_be_treated(client, school_op_token, seeded_db):
    """A treatment recorded after the issue is resolved is refused."""
    h = auth(school_op_token)
    issue = _report(client, _url(seeded_db), h)
    client.post(f"{issue}/resolve", headers=h)
    res = client.post(f"{issue}/treat", json={"treatment": "neem oil"}, headers=h)
    assert res.status_code == 409


def test_only_resolved_issues_can_be_reopened(client, school_op_token, seeded_db):
    """Reopening clears the resolved time; an open issue is a 409."""
    h = auth(school_op_token)
    issue = _report(client, _url(seeded_db), h)
    assert client.post(f"{issue}/reopen", headers=h).status_code == 409
    client.post(f"{issue}/resolve", headers=h)
    assert client.post(f"{issue}/reopen", headers=h).json()["resolved_at"] is None


def test_active_filter_leaves_out_resolved(client, school_op_token, seeded_db):
    """active=true lists only the issues still open."""
    url, h = _url(seeded_db), auth(school_op_token)
    client.post(f"{_report(client, url, h)}/resolve", headers=h)
    _report(client, url, h, name="root rot", kind="disease")
    assert [i["name"] for i in client.get(f"{url}?active=true", headers=h).json()] == ["root rot"]
    assert len(client.get(url, headers=h).json()) == 2


def test_issue_list_is_paged(client, school_op_token, seeded_db):
    """limit and offset walk the list without overlap."""
    url, h = _url(seeded_db), auth(school_op_token)
    for day in (1, 2, 3):
        _report(client, url, h, name=f"day {day}", found_at=f"2026-09-0{day}T07:00:00Z")
    first = client.get(f"{url}?limit=2", headers=h).json()
    rest = client.get(f"{url}?limit=2&offset=2", headers=h).json()
    assert [i["name"] for i in first + rest] == ["day 3", "day 2", "day 1"]
