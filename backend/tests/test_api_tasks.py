"""Tests for one-off and recurring tasks."""

from tests.conftest import auth, get_site, login


def test_recurring_task_moves_forward(client, admin_token, seeded_db):
    """Completing a recurring task moves its due date on instead of finishing it."""
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/tasks"
    t = client.post(url, headers=h, json={"title": "Clean reservoir", "every_days": 14}).json()
    done = client.post(f"{url}/{t['id']}/complete", headers=h).json()
    assert done["done"] is False and done["due_on"] > t["due_on"]


def test_one_off_task_is_done(client, admin_token, seeded_db):
    """Completing a one-off task removes it from the open list."""
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/tasks"
    t = client.post(url, headers=h, json={"title": "Replace pump"}).json()
    client.post(f"{url}/{t['id']}/complete", headers=h)
    assert client.get(url, headers=h).json() == []


def test_overdue_task_is_flagged_once(client, admin_token, seeded_db):
    """An overdue task is reminded once, not on every pass."""
    from datetime import timedelta

    from app import maintenance
    from app.models import Task, utcnow

    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Task(site_id=site.id, title="Calibrate pH", due_on=utcnow() - timedelta(days=1)))
    seeded_db.commit()
    assert maintenance.remind_overdue_tasks(seeded_db) == 1
    assert maintenance.remind_overdue_tasks(seeded_db) == 0


def test_new_task_is_not_overdue(client, admin_token, seeded_db):
    """A task just created is not overdue."""
    site = get_site(seeded_db, "GSS Maroua")
    t = client.post(f"/api/v1/sites/{site.id}/tasks", headers=auth(admin_token),
                    json={"title": "Check pump", "every_days": 7}).json()
    assert t["overdue"] is False


def test_done_tasks_listed_on_request(client, admin_token, seeded_db):
    """Finished one-off tasks come back with include_done."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/tasks", auth(admin_token)
    t = client.post(url, headers=h, json={"title": "Fix leak"}).json()
    client.post(f"{url}/{t['id']}/complete", headers=h)
    done = client.get(f"{url}?include_done=true", headers=h).json()
    assert [x["title"] for x in done] == ["Fix leak"]


def test_tasks_are_listed_soonest_first(client, admin_token, seeded_db):
    """Open tasks are listed by due date, soonest first."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/tasks", auth(admin_token)
    client.post(url, headers=h, json={"title": "Monthly", "every_days": 30})
    client.post(url, headers=h, json={"title": "Weekly", "every_days": 7})
    assert [t["title"] for t in client.get(url, headers=h).json()] == ["Weekly", "Monthly"]


def test_task_validation(client, admin_token, seeded_db):
    """A blank title or a repeat outside 1 to 365 days is a 422."""
    site = get_site(seeded_db, "GSS Maroua")
    url = f"/api/v1/sites/{site.id}/tasks"
    for bad in ({"title": ""}, {"title": "X", "every_days": 0},
                {"title": "X", "every_days": 366}):
        assert client.post(url, headers=auth(admin_token), json=bad).status_code == 422


def test_delete_task(client, admin_token, seeded_db):
    """A task can be deleted; an unknown one is a 404."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/tasks", auth(admin_token)
    t = client.post(url, headers=h, json={"title": "Wash filters"}).json()
    assert client.delete(f"{url}/{t['id']}", headers=h).status_code == 204
    assert client.delete(f"{url}/{t['id']}", headers=h).status_code == 404


def test_task_completion_is_audited(client, admin_token, seeded_db):
    """Completing a task leaves a task_completed audit entry."""
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/tasks", auth(admin_token)
    t = client.post(url, headers=h, json={"title": "Check EC probe"}).json()
    client.post(f"{url}/{t['id']}/complete", headers=h)
    res = client.get("/api/v1/admin/audit?action=task_completed", headers=h)
    assert any("Check EC probe" in e["detail"] for e in res.json())


def test_explicit_due_date_is_kept(client, admin_token, seeded_db):
    """A due date given in the past makes the task overdue straight away."""
    from datetime import timedelta

    from app.models import utcnow
    site = get_site(seeded_db, "GSS Maroua")
    due = (utcnow() - timedelta(days=2)).isoformat()
    t = client.post(f"/api/v1/sites/{site.id}/tasks", headers=auth(admin_token),
                    json={"title": "Late job", "due_on": due}).json()
    assert t["overdue"] is True


def test_completing_resets_the_reminder(client, admin_token, seeded_db):
    """After completing a recurring task it can be reminded again when next overdue."""
    from app.models import Task
    site = get_site(seeded_db, "GSS Maroua")
    url, h = f"/api/v1/sites/{site.id}/tasks", auth(admin_token)
    t = client.post(url, headers=h, json={"title": "Weekly clean", "every_days": 7}).json()
    client.post(f"{url}/{t['id']}/complete", headers=h)
    seeded_db.expire_all()
    task = seeded_db.get(Task, t["id"])
    assert task.reminded_at is None and task.last_done_at is not None


def test_other_organisation_cannot_see_tasks(client, seeded_db, other_org):
    """Another organisation's admin gets a 404 for this site's tasks."""
    site = get_site(seeded_db, "GSS Maroua")
    h = auth(login(client, "other_admin"))
    assert client.get(f"/api/v1/sites/{site.id}/tasks", headers=h).status_code == 404
