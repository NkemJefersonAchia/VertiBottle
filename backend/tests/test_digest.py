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
