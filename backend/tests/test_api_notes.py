"""Tests for handover notes."""

from tests.conftest import auth, get_site, login


def test_handover_notes_pinned_first(client, admin_token, seeded_db):
    """Pinned notes come before newer unpinned ones, and notes can be deleted."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}/notes"
    client.post(base, headers=auth(admin_token), json={"body": "Topped up 40 L"})
    client.post(base, headers=auth(admin_token), json={"body": "Pump noisy", "pinned": True})
    notes = client.get(base, headers=auth(admin_token)).json()
    assert [n["body"] for n in notes] == ["Pump noisy", "Topped up 40 L"]
    assert client.delete(f"{base}/{notes[0]['id']}", headers=auth(admin_token)).status_code == 204


def test_note_photo_must_be_an_image_data_url(client, admin_token, seeded_db):
    """Only image data URLs are accepted as note photos."""
    site = get_site(seeded_db, "GSS Maroua")
    base = f"/api/v1/sites/{site.id}/notes"
    ok = client.post(base, headers=auth(admin_token),
                     json={"body": "Leaf spots", "photo": "data:image/jpeg;base64,/9j/4AAQ"})
    assert ok.status_code == 201 and ok.json()["photo"].startswith("data:image/jpeg")
    bad = client.post(base, headers=auth(admin_token),
                      json={"body": "x", "photo": "javascript:alert(1)"})
    assert bad.status_code == 422


def test_operator_cannot_delete_someone_elses_note(client, admin_token, school_op_token,
                                                   seeded_db):
    """An operator cannot delete a note someone else wrote."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/notes"
    note = client.post(url, headers=auth(admin_token), json={"body": "Pump noisy"}).json()
    res = client.delete(f"{url}/{note['id']}", headers=auth(school_op_token))
    assert res.status_code == 403


def test_author_can_delete_own_note(client, school_op_token, seeded_db):
    """An operator can delete a note they wrote."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/notes", auth(school_op_token)
    note = client.post(url, headers=h, json={"body": "Topped up 20 L"}).json()
    assert note["author"] == "Aissatou Bello (teacher)"
    assert client.delete(f"{url}/{note['id']}", headers=h).status_code == 204


def test_coordinator_can_delete_any_note(client, school_op_token, coordinator_token,
                                         seeded_db):
    """Coordinators can delete notes written by others."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/notes"
    note = client.post(url, headers=auth(school_op_token), json={"body": "Old note"}).json()
    res = client.delete(f"{url}/{note['id']}", headers=auth(coordinator_token))
    assert res.status_code == 204


def test_note_body_is_required_and_bounded(client, admin_token, seeded_db):
    """An empty note or one over 2000 characters is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/notes"
    for body in ("", "x" * 2001):
        assert client.post(url, headers=auth(admin_token),
                           json={"body": body}).status_code == 422


def test_notes_limit_is_respected(client, admin_token, seeded_db):
    """The list returns at most `limit` notes."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/notes", auth(admin_token)
    for i in range(4):
        client.post(url, headers=h, json={"body": f"note {i}"})
    assert len(client.get(f"{url}?limit=2", headers=h).json()) == 2


def test_delete_unknown_note_is_404(client, admin_token, seeded_db):
    """Deleting a note that does not exist is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    res = client.delete(f"/api/v1/sites/{site.id}/notes/nope", headers=auth(admin_token))
    assert res.status_code == 404


def test_other_organisation_cannot_read_notes(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's notes."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/notes", headers=h).status_code == 404
