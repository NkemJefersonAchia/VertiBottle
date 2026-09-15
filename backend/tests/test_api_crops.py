"""Crop profile library: built-ins for everyone, own profiles per tenant."""

from tests.conftest import auth, get_site, login

CASSAVA = {
    "crop_name": "cassava", "ph_min": 5.5, "ph_max": 6.5, "ec_min": 1000, "ec_max": 1800,
    "water_temp_min": 20, "water_temp_max": 28, "air_temp_min": 22, "air_temp_max": 34,
    "humidity_min": 50, "humidity_max": 85, "water_level_min": 10, "water_level_max": 30,
    "light_min": 15000, "light_max": 50000,
}


def test_everyone_sees_the_built_in_library(client, agronomist_token):
    """Every role sees the four built-in crop profiles."""
    crops = client.get("/api/v1/crops", headers=auth(agronomist_token)).json()
    assert {c["crop_name"] for c in crops} == {"lettuce", "spinach", "amaranth", "basil"}
    assert all(c["organisation_id"] is None for c in crops)


def test_coordinator_creates_a_private_crop(client, coordinator_token, other_org):
    """A coordinator's new crop is private to their organisation."""
    res = client.post("/api/v1/crops", headers=auth(coordinator_token), json=CASSAVA)
    assert res.status_code == 201 and res.json()["organisation_id"] is not None
    mine = {c["crop_name"] for c in client.get(
        "/api/v1/crops", headers=auth(coordinator_token)).json()}
    theirs = {c["crop_name"] for c in client.get(
        "/api/v1/crops", headers=auth(login(client, "other_coord"))).json()}
    assert "cassava" in mine and "cassava" not in theirs


def test_crop_creation_rules(client, coordinator_token, school_op_token):
    """Operators cannot create crops; inverted bands and bad names are a 422 and a repeated name
    a 409.
    """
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
    """An organisation's own profile wins over a built-in one with the same name."""
    h = auth(admin_token)
    cool_lettuce = {**CASSAVA, "crop_name": "lettuce", "air_temp_max": 24}
    assert client.post("/api/v1/crops", headers=h, json=cool_lettuce).status_code == 201
    site = get_site(seeded_db, "Salak")  # basil
    res = client.patch(f"/api/v1/sites/{site.id}/thresholds", headers=h,
                       json={"crop_name": "lettuce"})
    assert res.json()["air_temp_max"] == 24


def _create(client, token, **overrides):
    """Create the test crop, with any fields overridden, and return it."""
    res = client.post("/api/v1/crops", headers=auth(token), json={**CASSAVA, **overrides})
    assert res.status_code == 201
    return res.json()


def test_update_own_crop(client, coordinator_token):
    """An organisation can edit its own crop profile."""
    crop = _create(client, coordinator_token)
    url, h = f"/api/v1/crops/{crop['id']}", auth(coordinator_token)
    assert client.patch(url, headers=h, json={"ph_max": 7.0}).json()["ph_max"] == 7.0
    assert client.patch(url, headers=h, json={"ph_min": 7.5}).status_code == 422


def test_built_in_and_foreign_crops_are_not_editable(client, coordinator_token, other_org):
    """Built-in and other organisations' profiles cannot be edited."""
    h = auth(coordinator_token)
    built_in = client.get("/api/v1/crops", headers=h).json()[0]
    res = client.patch(f"/api/v1/crops/{built_in['id']}", headers=h, json={"ph_max": 7})
    assert res.status_code == 403
    foreign = _create(client, login(client, "other_coord"))
    res = client.patch(f"/api/v1/crops/{foreign['id']}", headers=h, json={"ph_max": 7})
    assert res.status_code == 404
    assert client.delete(f"/api/v1/crops/{foreign['id']}", headers=h).status_code == 404


def test_delete_refuses_crops_in_use(client, admin_token, seeded_db):
    """A crop still grown at a site cannot be deleted."""
    crop = _create(client, admin_token)
    h = auth(admin_token)
    site = get_site(seeded_db, "Salak")
    client.patch(f"/api/v1/sites/{site.id}/thresholds", headers=h, json={"crop_name": "cassava"})
    assert client.delete(f"/api/v1/crops/{crop['id']}", headers=h).status_code == 409
    client.patch(f"/api/v1/sites/{site.id}/thresholds", headers=h, json={"crop_name": "basil"})
    assert client.delete(f"/api/v1/crops/{crop['id']}", headers=h).status_code == 204


def test_delete_unused_own_crop(client, coordinator_token):
    """An own crop no site uses can be deleted, and the deletion is audited."""
    crop = _create(client, coordinator_token)
    h = auth(coordinator_token)
    assert client.delete(f"/api/v1/crops/{crop['id']}", headers=h).status_code == 204
    res = client.get("/api/v1/admin/audit?action=crop_deleted", headers=h)
    assert any(e["detail"] == "cassava" for e in res.json())


def test_delete_unknown_crop_is_404(client, coordinator_token):
    """Deleting a crop that does not exist is a 404."""
    assert client.delete("/api/v1/crops/nope",
                         headers=auth(coordinator_token)).status_code == 404


def test_crop_creation_is_audited(client, coordinator_token):
    """Creating a crop leaves a crop_created audit entry."""
    _create(client, coordinator_token, crop_name="okra")
    res = client.get("/api/v1/admin/audit?action=crop_created",
                     headers=auth(coordinator_token))
    assert any(e["detail"] == "okra" for e in res.json())


def test_crop_edits_are_audited_per_changed_field(client, coordinator_token):
    """Each changed band end is audited with its old and new value; unchanged ones are not."""
    crop = _create(client, coordinator_token)
    h = auth(coordinator_token)
    client.patch(f"/api/v1/crops/{crop['id']}", headers=h, json={"ph_max": 6.8, "ph_min": 5.5})
    rows = client.get("/api/v1/admin/audit?action=crop_changed", headers=h).json()
    assert [e["detail"] for e in rows] == ["cassava.ph_max: 6.5 -> 6.8"]


def test_crop_edit_cannot_invert_a_band(client, coordinator_token):
    """Moving one end of a crop's band past the other is a 422."""
    crop = _create(client, coordinator_token)
    res = client.patch(f"/api/v1/crops/{crop['id']}", headers=auth(coordinator_token),
                       json={"ph_min": 7.0})
    assert res.status_code == 422


def test_own_crops_are_listed_before_built_ins(client, coordinator_token):
    """The organisation's own crops come before the built-in library."""
    _create(client, coordinator_token, crop_name="zucchini")
    names = [c["crop_name"] for c in client.get("/api/v1/crops",
                                                headers=auth(coordinator_token)).json()]
    assert names[0] == "zucchini"


def test_operators_cannot_delete_crops(client, coordinator_token, school_op_token):
    """Operators cannot delete crop profiles."""
    crop = _create(client, coordinator_token)
    assert client.delete(f"/api/v1/crops/{crop['id']}",
                         headers=auth(school_op_token)).status_code == 403
