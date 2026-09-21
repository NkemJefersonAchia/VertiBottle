"""Tests for the seedling nursery."""

from app.models import SeedTray, utcnow
from tests.conftest import auth, get_site


def test_seedlings_left():
    """What came up minus what was planted out, and nothing before counting or after closing."""
    assert SeedTray(seeds=50, transplanted=0).seedlings_left == 0
    assert SeedTray(seeds=50, germinated=40, transplanted=15).seedlings_left == 25
    closed = SeedTray(seeds=50, germinated=40, transplanted=15, closed_at=utcnow())
    assert closed.seedlings_left == 0


def test_ready_on_counts_from_sowing():
    """A tray is ready its days_to_transplant after sowing."""
    now = utcnow()
    tray = SeedTray(sown_on=now, days_to_transplant=10)
    assert (tray.ready_on - now).days == 10


def _url(db, site="GSS Maroua"):
    """The site's nursery address."""
    return f"/api/v1/sites/{get_site(db, site).id}/trays"


def _sow(client, db, headers, **extra):
    """Sow 50 lettuce seeds and return the tray's address."""
    res = client.post(_url(db), json={"crop_name": "lettuce", "seeds": 50, **extra},
                      headers=headers)
    assert res.status_code == 201, res.text
    return f"{_url(db)}/{res.json()['id']}"


def test_sow_a_tray(client, school_op_token, seeded_db):
    """A new tray has not been counted, and nothing has been planted out."""
    res = client.post(_url(seeded_db), json={"crop_name": "lettuce", "seeds": 50},
                      headers=auth(school_op_token))
    tray = res.json()
    assert res.status_code == 201
    assert (tray["germinated"], tray["transplanted"], tray["seedlings_left"]) == (None, 0, 0)


def test_trays_are_listed_newest_first(client, school_op_token, seeded_db):
    """The most recently sown tray comes first, whatever order they were entered in."""
    h = auth(school_op_token)
    _sow(client, seeded_db, h, crop_name="basil", sown_on="2026-09-02T07:00:00Z")
    _sow(client, seeded_db, h, crop_name="okra", sown_on="2026-09-01T07:00:00Z")
    names = [x["crop_name"] for x in client.get(_url(seeded_db), headers=h).json()]
    assert names == ["basil", "okra"]


def test_tray_list_is_paged(client, school_op_token, seeded_db):
    """limit and offset walk the list without overlap."""
    h = auth(school_op_token)
    for day in (1, 2, 3):
        _sow(client, seeded_db, h, crop_name=f"day {day}", sown_on=f"2026-09-0{day}T07:00:00Z")
    first = client.get(f"{_url(seeded_db)}?limit=2", headers=h).json()
    rest = client.get(f"{_url(seeded_db)}?limit=2&offset=2", headers=h).json()
    assert [x["crop_name"] for x in first + rest] == ["day 3", "day 2", "day 1"]


def test_cannot_sow_in_the_future(client, school_op_token, seeded_db):
    """A sowing date that has not come yet is a 422."""
    res = client.post(_url(seeded_db), headers=auth(school_op_token),
                      json={"crop_name": "lettuce", "seeds": 5, "sown_on": "2999-01-01T07:00:00Z"})
    assert res.status_code == 422


def _audited(client, token, action):
    """The details logged for an action, newest first."""
    res = client.get(f"/api/v1/admin/audit?action={action}", headers=auth(token))
    return [e["detail"] for e in res.json()]


def test_sowing_is_audited(client, school_op_token, admin_token, seeded_db):
    """Sowing leaves an audit entry with the crop and the number of seeds."""
    _sow(client, seeded_db, auth(school_op_token))
    assert _audited(client, admin_token, "tray_sown") == [
        "GSS Maroua Bottle Farm: 50 lettuce"]


def _count(client, tray, headers, n):
    """Record that n seeds came up."""
    return client.post(f"{tray}/germination", json={"germinated": n}, headers=headers)


def test_recount_replaces_the_count(client, school_op_token, seeded_db):
    """Late seeds come up too, so the last count stands."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 30)
    assert _count(client, tray, h, 40).json()["seedlings_left"] == 40


def test_cannot_count_more_than_were_sown(client, school_op_token, seeded_db):
    """50 seeds cannot give 51 seedlings."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    assert _count(client, tray, h, 50).status_code == 200
    assert _count(client, tray, h, 51).status_code == 409


def test_germination_rate(client, school_op_token, seeded_db):
    """40 of 50 is 80%; a tray where nothing came up is 0%, not unknown."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    assert client.get(_url(seeded_db), headers=h).json()[0]["germination_percent"] is None
    assert _count(client, tray, h, 40).json()["germination_percent"] == 80.0
    assert _count(client, tray, h, 0).json()["germination_percent"] == 0


def test_counting_is_audited(client, school_op_token, admin_token, seeded_db):
    """A count leaves an audit entry."""
    h = auth(school_op_token)
    _count(client, _sow(client, seeded_db, h), h, 40)
    assert _audited(client, admin_token, "tray_counted") == ["lettuce: 40 of 50 came up"]


def _transplant(client, tray, headers, n, **extra):
    """Plant n seedlings out."""
    return client.post(f"{tray}/transplant", json={"plants": n, **extra}, headers=headers)


def test_transplant_starts_a_batch(client, school_op_token, seeded_db):
    """The seedlings leave the tray and show up as a growing batch."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 40)
    out = _transplant(client, tray, h, 30, days_to_harvest=35).json()
    assert (out["tray"]["transplanted"], out["tray"]["seedlings_left"]) == (30, 10)
    batches = client.get(_url(seeded_db).replace("/trays", "/batches"), headers=h).json()
    batch = next(b for b in batches if b["id"] == out["batch_id"])
    assert (batch["crop_name"], batch["plants"], batch["days_to_harvest"], batch["status"]) == (
        "lettuce", 30, 35, "growing")


def test_cannot_transplant_more_than_are_left(client, school_op_token, seeded_db):
    """Too many seedlings is a 409 and plants nothing."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 20)
    assert _transplant(client, tray, h, 15).status_code == 201
    assert _transplant(client, tray, h, 6).status_code == 409
    assert client.get(_url(seeded_db), headers=h).json()[0]["transplanted"] == 15


def test_transplant_needs_a_count(client, school_op_token, seeded_db):
    """A tray nobody has counted says so, rather than that it is empty."""
    h = auth(school_op_token)
    res = _transplant(client, _sow(client, seeded_db, h), h, 1)
    assert res.status_code == 409 and "Count" in res.text


def test_empty_tray_closes(client, school_op_token, seeded_db):
    """Planting out the last seedling finishes the tray."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 20)
    assert _transplant(client, tray, h, 19).json()["tray"]["closed_at"] is None
    assert _transplant(client, tray, h, 1).json()["tray"]["closed_at"]


def test_planting_out_is_audited(client, school_op_token, admin_token, seeded_db):
    """Planting out leaves an audit entry."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 20)
    _transplant(client, tray, h, 12)
    assert _audited(client, admin_token, "tray_transplanted") == ["lettuce: 12 planted out"]


def test_recount_cannot_go_below_planted_out(client, school_op_token, seeded_db):
    """The count covers every seed that came up, including those already planted out."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 30)
    _transplant(client, tray, h, 20)
    assert _count(client, tray, h, 19).status_code == 409
    assert _count(client, tray, h, 25).json()["seedlings_left"] == 5


def test_discard_keeps_the_counts(client, school_op_token, seeded_db):
    """A discarded tray has nothing left to plant, but its germination rate stays."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 10)
    out = client.post(f"{tray}/discard", headers=h).json()
    assert out["closed_at"]
    assert (out["seedlings_left"], out["germination_percent"]) == (0, 20.0)


def test_closed_tray_is_final(client, school_op_token, seeded_db):
    """A closed tray cannot be counted, planted out or discarded again."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    client.post(f"{tray}/discard", headers=h)
    assert _count(client, tray, h, 10).status_code == 409
    assert _transplant(client, tray, h, 1).status_code == 409
    assert client.post(f"{tray}/discard", headers=h).status_code == 409


def test_discarding_is_audited(client, school_op_token, admin_token, seeded_db):
    """The audit entry says how many seedlings were thrown away."""
    h = auth(school_op_token)
    tray = _sow(client, seeded_db, h)
    _count(client, tray, h, 10)
    client.post(f"{tray}/discard", headers=h)
    assert _audited(client, admin_token, "tray_discarded") == ["lettuce: 10 seedlings left"]


def test_active_filter_leaves_out_closed_trays(client, school_op_token, seeded_db):
    """active=true lists only the trays still in the nursery."""
    h = auth(school_op_token)
    client.post(f"{_sow(client, seeded_db, h)}/discard", headers=h)
    _sow(client, seeded_db, h, crop_name="basil")
    active = client.get(f"{_url(seeded_db)}?active=true", headers=h).json()
    assert [x["crop_name"] for x in active] == ["basil"]
    assert len(client.get(_url(seeded_db), headers=h).json()) == 2


def test_germination_by_crop(client, school_op_token, seeded_db):
    """Trays of a crop are added together, uncounted trays are left out, worst crop first."""
    h = auth(school_op_token)
    for crop, seeds, up in (("basil", 10, 9), ("okra", 100, 40), ("okra", 100, 60)):
        _count(client, _sow(client, seeded_db, h, crop_name=crop, seeds=seeds), h, up)
    _sow(client, seeded_db, h, crop_name="okra")
    rows = client.get(f"{_url(seeded_db)}/germination", headers=h).json()
    assert [(r["crop_name"], r["trays"], r["germination_percent"]) for r in rows] == [
        ("okra", 2, 50.0), ("basil", 1, 90.0)]


def test_other_organisation_sees_no_trays(client, school_op_token, other_org, seeded_db):
    """Another organisation's staff get a 404 for reading and for changing a tray."""
    from tests.conftest import login
    tray = _sow(client, seeded_db, auth(school_op_token))
    other = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=other).status_code == 404
    assert _count(client, tray, other, 10).status_code == 404


def test_tray_belongs_to_its_site(client, school_op_token, admin_token, seeded_db):
    """The right tray under the wrong site is a 404."""
    tray = _sow(client, seeded_db, auth(school_op_token))
    wrong = f"{_url(seeded_db, 'Makabay')}/{tray.rsplit('/', 1)[1]}"
    assert _count(client, wrong, auth(admin_token), 10).status_code == 404
