"""Tests for waste recorded with harvests."""

from tests.conftest import auth, get_site


def _url(db, site="GSS Maroua"):
    """The site's harvest log address."""
    return f"/api/v1/sites/{get_site(db, site).id}/harvests"


def test_waste_is_recorded(client, school_op_token, seeded_db):
    """A harvest keeps its waste; none is the default."""
    h = auth(school_op_token)
    res = client.post(_url(seeded_db), json={"crop_name": "okra", "quantity_kg": 5,
                                             "waste_kg": 0.5}, headers=h)
    assert res.status_code == 201 and res.json()["waste_kg"] == 0.5
    res = client.post(_url(seeded_db), json={"crop_name": "okra", "quantity_kg": 5}, headers=h)
    assert res.json()["waste_kg"] == 0


def test_waste_is_never_more_than_the_harvest(client, school_op_token, seeded_db):
    """6 kg thrown away out of 5 picked is a typing mistake."""
    res = client.post(_url(seeded_db), json={"crop_name": "okra", "quantity_kg": 5,
                                             "waste_kg": 6}, headers=auth(school_op_token))
    assert res.status_code == 422


def test_season_report_shows_waste(client, school_op_token, seeded_db):
    """1.5 kg thrown away out of 10 picked is 15%."""
    from app.models import Harvest
    h = auth(school_op_token)
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.query(Harvest).filter_by(site_id=site.id).delete()
    seeded_db.commit()
    for kg, waste in ((6, 1), (4, 0.5)):
        client.post(_url(seeded_db), json={"crop_name": "okra", "quantity_kg": kg,
                                           "waste_kg": waste}, headers=h)
    (row,) = client.get(f"/api/v1/sites/{site.id}/report/crops", headers=h).json()
    assert (row["harvested_kg"], row["waste_kg"], row["waste_percent"]) == (10, 1.5, 15.0)
