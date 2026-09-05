"""Tests for equipment run time."""

def test_runtime_hours_from_acked_commands(seeded_db):
    """On-time counts only between acknowledged on and off commands; a command the node never
    acknowledged did not run.
    """
    from datetime import timedelta

    from app.models import Actuator, Command, utcnow
    from app.routers.actuators import runtime_hours

    act = seeded_db.query(Actuator).first()
    now = utcnow()
    for hours_ago, on in ((5, True), (3, False), (1, True)):
        seeded_db.add(Command(node_id=act.node_id, actuator_id=act.id, turn_on=on,
                              source="manual", acked_at=now - timedelta(hours=hours_ago)))
    seeded_db.add(Command(node_id=act.node_id, actuator_id=act.id, turn_on=False,
                          source="manual"))  # never acknowledged
    seeded_db.flush()
    assert runtime_hours(seeded_db, act, now - timedelta(days=1), now) == 3.0
