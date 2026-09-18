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
