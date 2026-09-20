"""Tests for plants lost from a batch."""

from tests.conftest import auth, get_site


def _batch(client, db, headers, plants=40):
    """Plant a batch at GSS Maroua and return its address."""
    url = f"/api/v1/sites/{get_site(db, 'GSS Maroua').id}/batches"
    res = client.post(url, json={"crop_name": "lettuce", "plants": plants}, headers=headers)
    return f"{url}/{res.json()['id']}"


def _listed(client, batch_url, headers):
    """The batch as the batch list shows it."""
    url, batch_id = batch_url.rsplit("/", 1)
    return next(b for b in client.get(url, headers=headers).json() if b["id"] == batch_id)


def test_new_batch_has_lost_nothing(client, school_op_token, seeded_db):
    """A fresh batch has every plant alive."""
    h = auth(school_op_token)
    b = _listed(client, _batch(client, seeded_db, h), h)
    assert (b["plants_lost"], b["survival_percent"]) == (0, 100.0)


def test_losses_add_up(client, school_op_token, seeded_db):
    """Each loss lowers the survival rate of the batch."""
    h = auth(school_op_token)
    url = _batch(client, seeded_db, h)
    client.post(f"{url}/losses", json={"plants": 4, "reason": "root rot"}, headers=h)
    b = client.post(f"{url}/losses", json={"plants": 6}, headers=h).json()
    assert (b["plants_lost"], b["survival_percent"]) == (10, 75.0)


def test_cannot_lose_more_than_are_left(client, school_op_token, seeded_db):
    """A loss larger than the plants still alive is a 409."""
    h = auth(school_op_token)
    url = _batch(client, seeded_db, h, plants=5)
    assert client.post(f"{url}/losses", json={"plants": 3}, headers=h).status_code == 201
    assert client.post(f"{url}/losses", json={"plants": 3}, headers=h).status_code == 409


def test_finished_batch_takes_no_losses(client, school_op_token, seeded_db):
    """Once harvested, a batch's losses are final."""
    h = auth(school_op_token)
    url = _batch(client, seeded_db, h)
    client.patch(url, json={"status": "harvested"}, headers=h)
    assert client.post(f"{url}/losses", json={"plants": 1}, headers=h).status_code == 409


def test_loss_is_audited(client, school_op_token, admin_token, seeded_db):
    """A loss leaves an audit entry with the number and the reason."""
    h = auth(school_op_token)
    client.post(f"{_batch(client, seeded_db, h)}/losses",
                json={"plants": 2, "reason": "goats"}, headers=h)
    (entry,) = client.get("/api/v1/admin/audit?action=plants_lost",
                          headers=auth(admin_token)).json()
    assert entry["detail"] == "lettuce: 2 lost (goats)"


def test_losses_are_listed_newest_first(client, school_op_token, seeded_db):
    """The loss history shows each entry with its reason."""
    h = auth(school_op_token)
    url = _batch(client, seeded_db, h)
    for reason in ("root rot", "goats"):
        client.post(f"{url}/losses", json={"plants": 1, "reason": reason}, headers=h)
    losses = client.get(f"{url}/losses", headers=h).json()
    assert [x["reason"] for x in losses] == ["goats", "root rot"]


def test_other_organisations_cannot_touch_losses(client, school_op_token, other_org, seeded_db):
    """Another organisation gets a 404 for the batch's losses."""
    from tests.conftest import login
    url = f"{_batch(client, seeded_db, auth(school_op_token))}/losses"
    h = auth(login(client, "other_admin"))
    assert client.get(url, headers=h).status_code == 404
    assert client.post(url, json={"plants": 1}, headers=h).status_code == 404
