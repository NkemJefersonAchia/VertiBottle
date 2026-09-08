"""Tests for the harvest log and yields."""

from tests.conftest import auth, get_site, login


def test_record_list_and_delete_harvest(client, admin_token, seeded_db):
    """A harvest can be recorded, listed and deleted."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/harvests", auth(admin_token)
    res = client.post(url, headers=h, json={"crop_name": "Lettuce", "quantity_kg": 12.5})
    assert res.status_code == 201
    assert client.get(url, headers=h).json()[0]["quantity_kg"] == 12.5
    assert client.delete(f"{url}/{res.json()['id']}", headers=h).status_code == 204
    assert client.get(url, headers=h).json() == []


def test_harvest_validation(client, admin_token, seeded_db):
    """A negative harvest is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(admin_token),
                      json={"crop_name": "Lettuce", "quantity_kg": -1})
    assert res.status_code == 422


def test_harvest_for_unknown_batch_is_400(client, admin_token, seeded_db):
    """A harvest naming a batch that does not exist is a 400."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(admin_token),
                      json={"crop_name": "lettuce", "quantity_kg": 2, "batch_id": "nope"})
    assert res.status_code == 400


def test_yield_summary_totals_by_crop(client, admin_token, seeded_db):
    """The yield summary totals each crop, biggest first."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/harvests", auth(admin_token)
    for crop, kg in (("lettuce", 3), ("basil", 1.5), ("lettuce", 4)):
        client.post(url, headers=h, json={"crop_name": crop, "quantity_kg": kg})
    rows = client.get(f"{url}/summary", headers=h).json()
    assert rows == [{"crop_name": "lettuce", "harvests": 2, "total_kg": 7.0},
                    {"crop_name": "basil", "harvests": 1, "total_kg": 1.5}]


def test_harvest_deletion_is_audited(client, admin_token, seeded_db):
    """Deleting a harvest leaves a harvest_deleted audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/harvests", auth(admin_token)
    row = client.post(url, headers=h, json={"crop_name": "spinach", "quantity_kg": 1}).json()
    client.delete(f"{url}/{row['id']}", headers=h)
    res = client.get("/api/v1/admin/audit?action=harvest_deleted", headers=h)
    assert any("spinach" in e["detail"] for e in res.json())


def test_delete_unknown_harvest_is_404(client, admin_token, seeded_db):
    """Deleting a harvest that does not exist is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.delete(f"/api/v1/sites/{site.id}/harvests/nope", headers=auth(admin_token))
    assert res.status_code == 404


def test_other_organisation_cannot_see_harvests(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's harvests."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/harvests", headers=h).status_code == 404


def test_operator_can_record_a_harvest(client, school_op_token, seeded_db):
    """The site's own operator can record a harvest."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.post(f"/api/v1/sites/{site.id}/harvests", headers=auth(school_op_token),
                      json={"crop_name": "lettuce", "quantity_kg": 1.2})
    assert res.status_code == 201 and res.json()["recorded_by"] is not None
