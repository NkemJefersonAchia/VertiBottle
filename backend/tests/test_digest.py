"""Tests for the daily digest."""

from app import digest
from app.models import Organisation


def test_digest_lists_sites(seeded_db):
    """The digest starts with its title and lists the sites."""
    org = seeded_db.query(Organisation).first()
    text = digest.build_digest(seeded_db, org.id)
    assert text.startswith("VertiBottle daily summary")
    assert "GSS Maroua" in text


def test_digest_counts_alerts_open_alerts_and_harvest(seeded_db):
    """Each site's line counts the day's alerts, those still open, and kg harvested."""
    from app.models import AlertState, Harvest
    from tests.conftest import get_site, make_alert
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site)
    make_alert(seeded_db, site, state=AlertState.resolved)
    seeded_db.add(Harvest(site_id=site.id, crop_name="lettuce", quantity_kg=2.5))
    seeded_db.commit()
    line = next(x for x in digest.build_digest(seeded_db, site.organisation_id).splitlines()
                if site.name in x)
    assert line.endswith("2 alert(s), 1 open, 2.5 kg harvested")


def test_digest_leaves_out_watches(seeded_db):
    """Watches that never became alerts are not counted."""
    from app.models import AlertState
    from tests.conftest import get_site, make_alert
    site = get_site(seeded_db, "GSS Maroua")
    make_alert(seeded_db, site, state=AlertState.watch)
    text = digest.build_digest(seeded_db, site.organisation_id)
    assert f"{site.name}: 0 alert(s), 0 open" in text


def test_digest_leaves_out_inactive_sites(seeded_db):
    """Deactivated sites do not appear in the digest."""
    from tests.conftest import get_site
    site = get_site(seeded_db, "Salak")
    site.active = False
    seeded_db.commit()
    assert site.name not in digest.build_digest(seeded_db, site.organisation_id)


def test_digest_goes_to_staff_with_an_email(seeded_db, monkeypatch):
    """The digest is e-mailed to active coordinators and admins who have an address."""
    from app import providers
    from app.models import Role, User
    sent = []
    monkeypatch.setattr(providers, "deliver",
                        lambda ch, to, msg, subject="": sent.append((to, subject)))
    staff = seeded_db.query(User).filter(User.active.is_(True), User.email.is_not(None),
                                         User.role.in_((Role.coordinator, Role.admin))).all()
    assert digest.send_digests(seeded_db) == len(staff) == len(sent)
    assert all(subject == "VertiBottle daily summary" for _, subject in sent)


def test_digest_skips_staff_without_an_email(seeded_db, monkeypatch):
    """Nobody without an e-mail address is sent the digest."""
    from app import providers
    from app.models import User
    monkeypatch.setattr(providers, "deliver", lambda *a, **k: "sent")
    for u in seeded_db.query(User).all():
        u.email = None
    seeded_db.commit()
    assert digest.send_digests(seeded_db) == 0


def test_digest_mentions_open_plant_issues(seeded_db):
    """Only sites with an open plant issue mention one."""
    from app.models import PlantIssue, utcnow
    from tests.conftest import get_site
    sick, well = get_site(seeded_db, "GSS Maroua"), get_site(seeded_db, "Makabay")
    for site, resolved in ((sick, None), (well, utcnow())):
        seeded_db.add(PlantIssue(site_id=site.id, kind="pest", name="aphids", severity=1,
                                 plants_affected=3, resolved_at=resolved))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, sick.organisation_id).splitlines()
    assert next(x for x in lines if sick.name in x).endswith("1 plant issue(s) open")
    assert "plant issue" not in next(x for x in lines if well.name in x)


def test_digest_mentions_trays_due_for_planting_out(seeded_db):
    """A tray counts once its days are up, unless it has been closed."""
    from datetime import timedelta

    from app.models import SeedTray, utcnow
    from tests.conftest import get_site
    site, now = get_site(seeded_db, "GSS Maroua"), utcnow()
    for age, closed in ((20, None), (3, None), (20, now)):
        seeded_db.add(SeedTray(site_id=site.id, crop_name="okra", seeds=10, closed_at=closed,
                               days_to_transplant=14, sown_on=now - timedelta(days=age)))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, site.organisation_id).splitlines()
    assert next(x for x in lines if site.name in x).endswith("1 seed tray(s) ready to plant out")


def test_digest_mentions_orders_due_soon(seeded_db):
    """Overdue orders and those due within two days count; later and delivered ones do not."""
    from datetime import timedelta

    from app.models import Order, utcnow
    from tests.conftest import get_site
    site, today = get_site(seeded_db, "GSS Maroua"), utcnow().date()
    for days, status in ((-1, "open"), (2, "open"), (3, "open"), (0, "delivered")):
        seeded_db.add(Order(site_id=site.id, buyer="Hotel", crop_name="okra", quantity_kg=1,
                            amount=500, due_on=today + timedelta(days=days), status=status))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, site.organisation_id).splitlines()
    assert ", 2 order(s) due" in next(x for x in lines if site.name in x)


def test_digest_mentions_equipment_needing_attention(seeded_db):
    """Broken and overdue equipment count; working and retired equipment do not."""
    from datetime import timedelta

    from app.models import Equipment, utcnow
    from tests.conftest import get_site
    site, today = get_site(seeded_db, "GSS Maroua"), utcnow().date()
    for status, age in (("broken", 1), ("working", 40), ("working", 1), ("retired", 40)):
        seeded_db.add(Equipment(site_id=site.id, name="Pump", kind="pump", status=status,
                                service_every_days=30, serviced_on=today - timedelta(days=age)))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, site.organisation_id).splitlines()
    line = next(x for x in lines if site.name in x)
    assert line.endswith("2 equipment item(s) need attention")


def test_digest_mentions_sowings_due(seeded_db):
    """An order due soon enough that its seeds must go in this week is mentioned."""
    from datetime import timedelta

    from app.models import Order, utcnow
    from tests.conftest import get_site
    site, today = get_site(seeded_db, "GSS Maroua"), utcnow().date()
    for days in (60, 200):
        seeded_db.add(Order(site_id=site.id, buyer="Hotel", crop_name="mint", quantity_kg=1,
                            amount=500, due_on=today + timedelta(days=days)))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, site.organisation_id).splitlines()
    assert next(x for x in lines if site.name in x).endswith("1 sowing(s) due")


def test_digest_mentions_withholding(seeded_db):
    """A site sprayed with a waiting period says until when not to harvest."""
    from datetime import timedelta

    from app.models import PlantIssue, utcnow
    from tests.conftest import get_site
    site = get_site(seeded_db, "GSS Maroua")
    seeded_db.add(PlantIssue(site_id=site.id, kind="pest", name="aphids", severity=1,
                             plants_affected=3, treatment="pyrethrin", treated_at=utcnow(),
                             withhold_days=5, resolved_at=utcnow()))
    seeded_db.commit()
    lines = digest.build_digest(seeded_db, site.organisation_id).splitlines()
    line = next(x for x in lines if site.name in x)
    assert line.endswith(f"do not harvest before {utcnow().date() + timedelta(days=5)}")
