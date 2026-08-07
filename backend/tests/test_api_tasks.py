from tests.conftest import auth, get_site


def test_recurring_task_moves_forward(client, admin_token, seeded_db):
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/tasks"
    t = client.post(url, headers=h, json={"title": "Clean reservoir", "every_days": 14}).json()
    done = client.post(f"{url}/{t['id']}/complete", headers=h).json()
    assert done["done"] is False and done["due_on"] > t["due_on"]


def test_one_off_task_is_done(client, admin_token, seeded_db):
    site = get_site(seeded_db, "GSS Maroua")
    h, url = auth(admin_token), f"/api/v1/sites/{site.id}/tasks"
    t = client.post(url, headers=h, json={"title": "Replace pump"}).json()
    client.post(f"{url}/{t['id']}/complete", headers=h)
    assert client.get(url, headers=h).json() == []


def test_overdue_task_is_flagged_once(client, admin_token, seeded_db):
    from datetime import timedelta

    from app import maintenance
    from app.models import Task, utcnow

    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(Task(site_id=site.id, title="Calibrate pH", due_on=utcnow() - timedelta(days=1)))
    seeded_db.commit()
    assert maintenance.remind_overdue_tasks(seeded_db) == 1
    assert maintenance.remind_overdue_tasks(seeded_db) == 0
