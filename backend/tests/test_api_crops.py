"""Crop profile library: built-ins for everyone, own profiles per tenant."""

from tests.conftest import auth, get_site, login

CASSAVA = {
    "crop_name": "cassava", "ph_min": 5.5, "ph_max": 6.5, "ec_min": 1000, "ec_max": 1800,
    "water_temp_min": 20, "water_temp_max": 28, "air_temp_min": 22, "air_temp_max": 34,
    "humidity_min": 50, "humidity_max": 85, "water_level_min": 10, "water_level_max": 30,
    "light_min": 15000, "light_max": 50000,
}


def test_everyone_sees_the_built_in_library(client, agronomist_token):
    crops = client.get("/api/v1/crops", headers=auth(agronomist_token)).json()
    assert {c["crop_name"] for c in crops} == {"lettuce", "spinach", "amaranth", "basil"}
    assert all(c["organisation_id"] is None for c in crops)


def test_coordinator_creates_a_private_crop(client, coordinator_token, other_org):
    res = client.post("/api/v1/crops", headers=auth(coordinator_token), json=CASSAVA)
    assert res.status_code == 201 and res.json()["organisation_id"] is not None
    mine = {c["crop_name"] for c in client.get(
        "/api/v1/crops", headers=auth(coordinator_token)).json()}
    theirs = {c["crop_name"] for c in client.get(
        "/api/v1/crops", headers=auth(login(client, "other_coord"))).json()}
    assert "cassava" in mine and "cassava" not in theirs


def test_crop_creation_rules(client, coordinator_token, school_op_token):
    h = auth(coordinator_token)
    assert client.post("/api/v1/crops", headers=auth(school_op_token),
                       json=CASSAVA).status_code == 403
    assert client.post("/api/v1/crops", headers=h,
                       json={**CASSAVA, "ph_min": 7.0}).status_code == 422   # inverted
    assert client.post("/api/v1/crops", headers=h,
                       json={**CASSAVA, "crop_name": "Bad Name!"}).status_code == 422
    assert client.post("/api/v1/crops", headers=h, json=CASSAVA).status_code == 201
    assert client.post("/api/v1/crops", headers=h, json=CASSAVA).status_code == 409


def test_own_crop_shadows_built_in_of_the_same_name(client, admin_token, seeded_db):
    h = auth(admin_token)
    cool_lettuce = {**CASSAVA, "crop_name": "lettuce", "air_temp_max": 24}
    assert client.post("/api/v1/crops", headers=h, json=cool_lettuce).status_code == 201
    site = get_site(seeded_db, "Salak")  # basil
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds", headers=h,
                       json={"crop_name": "lettuce"})
    assert res.json()["air_temp_max"] == 24
