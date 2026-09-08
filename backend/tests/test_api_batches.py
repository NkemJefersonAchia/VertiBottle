"""Tests for planting batches."""

from tests.conftest import auth, get_site, login


def test_batch_lifecycle(client, admin_token, seeded_db):
    """A batch is planted, harvested against, and marked harvested with its total kg and grams
    per plant.
    """
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/batches"
    b = client.post(url, headers=h, json={"crop_name": "lettuce", "plants": 40,
                                          "days_to_harvest": 30}).json()
    assert b["days_left"] in (29, 30) and b["status"] == "growing"
    client.post(f"/api/v1/sites/{site.id}/harvests", headers=h,
                json={"crop_name": "lettuce", "quantity_kg": 4.2, "batch_id": b["id"]})
    b = client.patch(f"{url}/{b['id']}", headers=h, json={"status": "harvested"}).json()
    assert b["harvested_kg"] == 4.2 and b["status"] == "harvested"
    assert b["grams_per_plant"] == 105.0


def test_stage_follows_age():
    """A batch's stage follows its age: vegetative mid-cycle, ready once past its harvest date."""
    from datetime import timedelta

    from app.models import Batch, utcnow

    b = Batch(planted_on=utcnow() - timedelta(days=20), days_to_harvest=40, status="growing")
    assert b.stage == "vegetative"
    b.planted_on = utcnow() - timedelta(days=41)
    assert b.stage == "ready"


def test_new_batch_defaults(client, admin_token, seeded_db):
    """A new batch is growing, planted today and due in 45 days."""
    site = get_site(seeded_db, "GSS Maroua")
    b = client.post(f"/api/v1/sites/{site.id}/batches", headers=auth(admin_token),
                    json={"crop_name": "basil", "plants": 24}).json()
    assert b["status"] == "growing" and b["days_to_harvest"] == 45
    assert b["days_left"] in (44, 45) and b["harvested_kg"] == 0


def test_batch_needs_plants(client, admin_token, seeded_db):
    """A batch with no plants, or with an impossible growing time, is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/batches"
    for bad in ({"plants": 0}, {"plants": 10, "days_to_harvest": 0},
                {"plants": 10, "days_to_harvest": 731}):
        assert client.post(url, headers=auth(admin_token),
                           json={"crop_name": "basil", **bad}).status_code == 422


def test_batch_can_be_marked_failed(client, admin_token, seeded_db):
    """A batch can be marked failed with a note, and an unknown status is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/batches", auth(admin_token)
    b = client.post(url, headers=h, json={"crop_name": "spinach", "plants": 12}).json()
    res = client.patch(f"{url}/{b['id']}", headers=h,
                       json={"status": "failed", "notes": "root rot"})
    assert res.json()["status"] == "failed" and res.json()["notes"] == "root rot"
    assert client.patch(f"{url}/{b['id']}", headers=h,
                        json={"status": "eaten"}).status_code == 422


def test_update_unknown_batch_is_404(client, admin_token, seeded_db):
    """Updating a batch that does not exist is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.patch(f"/api/v1/sites/{site.id}/batches/nope", headers=auth(admin_token),
                       json={"status": "harvested"})
    assert res.status_code == 404


def test_planting_is_audited(client, admin_token, seeded_db):
    """Each new batch leaves a batch_planted audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    client.post(f"/api/v1/sites/{site.id}/batches", headers=auth(admin_token),
                json={"crop_name": "amaranth", "plants": 30})
    res = client.get("/api/v1/admin/audit?action=batch_planted", headers=auth(admin_token))
    assert any("30 amaranth" in e["detail"] for e in res.json())


def test_other_organisation_cannot_see_batches(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's batches."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/batches", headers=h).status_code == 404


def test_days_left_never_goes_negative(client, admin_token, seeded_db):
    """A batch past its harvest date shows 0 days left, not a negative number."""
    from datetime import timedelta

    from app.models import utcnow
    site = get_site(seeded_db, "GSS Maroua")
    planted = (utcnow() - timedelta(days=60)).isoformat()
    b = client.post(f"/api/v1/sites/{site.id}/batches", headers=auth(admin_token),
                    json={"crop_name": "lettuce", "plants": 10, "planted_on": planted}).json()
    assert b["days_left"] == 0
