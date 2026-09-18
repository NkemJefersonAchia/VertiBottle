"""Tests for the plant issue log."""

from tests.conftest import auth, get_site


def _url(db, fragment="GSS Maroua"):
    """The issue log address of the first site whose name contains the fragment."""
    return f"/api/v1/sites/{get_site(db, fragment).id}/issues"


def test_issue_log_starts_empty(client, school_op_token, seeded_db):
    """A site with nothing recorded has an empty list."""
    res = client.get(_url(seeded_db), headers=auth(school_op_token))
    assert res.status_code == 200 and res.json() == []
