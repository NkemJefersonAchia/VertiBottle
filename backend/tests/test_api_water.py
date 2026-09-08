"""Tests for the water log."""

from tests.conftest import auth, get_site, login


def test_water_log_and_litres_per_kg(client, admin_token, seeded_db):
    """Top-ups and harvests give litres per kg, and a top-up can be deleted."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}"
    assert client.post(f"{base}/water", headers=auth(admin_token),
                       json={"litres": 120}).status_code == 201
    client.post(f"{base}/harvests", headers=auth(admin_token),
                json={"crop_name": "lettuce", "quantity_kg": 8})
    summary = client.get(f"{base}/water/summary", headers=auth(admin_token)).json()
    assert summary["litres"] == 120 and summary["litres_per_kg"] == 15.0
    rows = client.get(f"{base}/water", headers=auth(admin_token)).json()
    assert client.delete(f"{base}/water/{rows[0]['id']}",
                         headers=auth(admin_token)).status_code == 204


def test_litres_per_kg_is_empty_without_harvests(client, admin_token, seeded_db):
    """With water used but nothing harvested, litres per kg is null rather than infinite."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}/water"
    client.post(base, headers=auth(admin_token), json={"litres": 40})
    summary = client.get(f"{base}/summary", headers=auth(admin_token)).json()
    assert summary["litres"] == 40 and summary["litres_per_kg"] is None


def test_topup_must_be_positive(client, admin_token, seeded_db):
    """A zero or negative top-up is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    for litres in (0, -3):
        assert client.post(f"/api/v1/sites/{site.id}/water", headers=auth(admin_token),
                           json={"litres": litres}).status_code == 422


def test_delete_unknown_topup_is_404(client, admin_token, seeded_db):
    """Deleting a top-up that does not exist is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.delete(f"/api/v1/sites/{site.id}/water/nope", headers=auth(admin_token))
    assert res.status_code == 404


def test_old_topups_fall_outside_the_summary(client, admin_token, seeded_db):
    """Top-ups older than the window are not counted."""
    from datetime import timedelta

    from app.models import utcnow
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}/water"
    old = (utcnow() - timedelta(days=45)).isoformat()
    client.post(base, headers=auth(admin_token), json={"litres": 80, "topped_on": old})
    assert client.get(f"{base}/summary", headers=auth(admin_token)).json()["litres"] == 0
    assert client.get(f"{base}/summary?days=60",
                      headers=auth(admin_token)).json()["litres"] == 80


def test_topup_is_audited(client, admin_token, seeded_db):
    """Each top-up leaves a water_topped_up audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    client.post(f"/api/v1/sites/{site.id}/water", headers=auth(admin_token), json={"litres": 25})
    res = client.get("/api/v1/admin/audit?action=water_topped_up", headers=auth(admin_token))
    assert any("25 L" in e["detail"] for e in res.json())


def test_other_organisation_cannot_log_water(client, seeded_db, other_org):
    """Another organisation's admin cannot add to this site's water log."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.post(f"/api/v1/sites/{site.id}/water", headers=h,
                       json={"litres": 10}).status_code == 404
