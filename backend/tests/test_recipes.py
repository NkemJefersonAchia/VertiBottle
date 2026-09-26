"""Tests for nutrient recipes."""

from tests.conftest import auth, get_site

MIX = {"name": "Leafy greens", "items": [
    {"product": "Part A", "per_10_litres": 20, "unit": "ml"},
    {"product": "Part B", "per_10_litres": 20},
    {"product": "Epsom salt", "per_10_litres": 5, "unit": "g"}]}


def _url(db, site="GSS Maroua"):
    """The site's recipes address."""
    return f"/api/v1/sites/{get_site(db, site).id}/recipes"


def _save(client, db, headers, **extra):
    """Save the leafy greens mix; returns its address."""
    res = client.post(_url(db), json={**MIX, **extra}, headers=headers)
    assert res.status_code == 201, res.text
    return f"{_url(db)}/{res.json()['id']}"


def test_save_a_recipe(client, school_op_token, seeded_db):
    """The products keep the order they were given in, and ml is the default unit."""
    res = client.post(_url(seeded_db), json=MIX, headers=auth(school_op_token))
    assert res.status_code == 201
    assert [(i["product"], i["unit"]) for i in res.json()["items"]] == [
        ("Part A", "ml"), ("Part B", "ml"), ("Epsom salt", "g")]


def test_a_recipe_needs_a_product(client, school_op_token, seeded_db):
    """An empty mix is a mistake."""
    res = client.post(_url(seeded_db), json={"name": "Water", "items": []},
                      headers=auth(school_op_token))
    assert res.status_code == 422


def test_recipes_are_listed_by_name(client, school_op_token, seeded_db):
    """Recipes come in alphabetical order, each site seeing its own."""
    h = auth(school_op_token)
    _save(client, seeded_db, h, name="Tomato flowering")
    _save(client, seeded_db, h, name="Seedlings")
    names = [r["name"] for r in client.get(_url(seeded_db), headers=h).json()]
    assert names == ["Seedlings", "Tomato flowering"]


def test_names_are_unique_per_site(client, school_op_token, admin_token, seeded_db):
    """A second "Leafy greens" at the same site is a 409; another site may have one."""
    _save(client, seeded_db, auth(school_op_token))
    res = client.post(_url(seeded_db), json=MIX, headers=auth(school_op_token))
    assert res.status_code == 409
    other = client.post(_url(seeded_db, "Makabay"), json=MIX, headers=auth(admin_token))
    assert other.status_code == 201


def test_delete_a_recipe(client, school_op_token, admin_token, seeded_db):
    """A recipe is deleted once, and only through its own site."""
    h = auth(school_op_token)
    recipe = _save(client, seeded_db, h)
    wrong = f"{_url(seeded_db, 'Makabay')}/{recipe.rsplit('/', 1)[1]}"
    assert client.delete(wrong, headers=auth(admin_token)).status_code == 404
    assert client.delete(recipe, headers=h).status_code == 204
    assert client.delete(recipe, headers=h).status_code == 404
    assert client.get(_url(seeded_db), headers=h).json() == []


def test_mix_scales_to_the_litres(client, school_op_token, seeded_db):
    """80 litres takes 8 times the amounts written for 10."""
    h = auth(school_op_token)
    doses = client.get(f"{_save(client, seeded_db, h)}/mix?litres=80", headers=h).json()
    assert [(d["product"], d["amount"], d["unit"]) for d in doses] == [
        ("Part A", 160, "ml"), ("Part B", 160, "ml"), ("Epsom salt", 40, "g")]


def test_mix_checks_the_stock(client, school_op_token, seeded_db):
    """Stock under the product's name and unit is compared; anything else is unknown."""
    from app.models import StockItem
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.query(StockItem).filter_by(site_id=site.id).delete()
    seeded_db.add_all([StockItem(site_id=site.id, name="Part A", unit="ml", quantity=500),
                       StockItem(site_id=site.id, name="Part B", unit="ml", quantity=100),
                       StockItem(site_id=site.id, name="Epsom salt", unit="kg", quantity=5)])
    seeded_db.commit()
    h = auth(school_op_token)
    doses = client.get(f"{_save(client, seeded_db, h)}/mix?litres=80", headers=h).json()
    assert [(d["in_stock"], d["enough"]) for d in doses] == [(500, True), (100, False),
                                                              (None, None)]


def test_mixing_logs_doses_and_uses_stock(client, school_op_token, seeded_db):
    """Each product becomes a dose noted with the recipe, and stocked ones are taken off."""
    from app.models import StockItem
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.query(StockItem).filter_by(site_id=site.id).delete()
    seeded_db.add(StockItem(site_id=site.id, name="Part A", unit="l", quantity=2))
    seeded_db.commit()
    h = auth(school_op_token)
    res = client.post(f"{_save(client, seeded_db, h)}/mix", json={"litres": 50}, headers=h)
    assert res.status_code == 201
    log = client.get(f"/api/v1/sites/{site.id}/dosings", headers=h).json()[:3]
    assert sorted((d["product"], d["amount"], d["notes"]) for d in log) == [
        ("Epsom salt", 25, "Leafy greens, 50 L"), ("Part A", 100, "Leafy greens, 50 L"),
        ("Part B", 100, "Leafy greens, 50 L")]
    seeded_db.expire_all()
    assert seeded_db.query(StockItem).filter_by(site_id=site.id).one().quantity == 1.9


def test_mixing_is_audited(client, school_op_token, admin_token, seeded_db):
    """One audit entry per mix, not per product."""
    h = auth(school_op_token)
    client.post(f"{_save(client, seeded_db, h)}/mix", json={"litres": 50}, headers=h)
    entries = client.get("/api/v1/admin/audit?action=recipe_mixed",
                         headers=auth(admin_token)).json()
    assert [e["detail"] for e in entries] == ["Leafy greens: 50 L"]


def test_other_organisation_cannot_use_recipes(client, school_op_token, other_org, seeded_db):
    """Another organisation gets a 404 for the list, the preview and the mix."""
    from tests.conftest import login
    recipe = _save(client, seeded_db, auth(school_op_token))
    other = auth(login(client, "other_admin"))
    assert client.get(_url(seeded_db), headers=other).status_code == 404
    assert client.get(f"{recipe}/mix?litres=10", headers=other).status_code == 404
    assert client.post(f"{recipe}/mix", json={"litres": 10}, headers=other).status_code == 404
