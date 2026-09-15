"""Unit tests for the alert lifecycle — the one piece of logic where a bug
silently breaks the whole product promise (SRS 5.5: maximum reliability)."""

import pytest

from app.models import Alert, AlertState, Parameter
from app.state_machine import IllegalTransition, transition


def make_alert(state=AlertState.watch):
    """An unsaved pH alert in the given state."""
    return Alert(
        site_id="s", parameter=Parameter.ph, state=state,
        trigger_value=4.8, band_min=5.5, band_max=6.5,
    )


def test_happy_path_full_lifecycle():
    """An alert can go all the way from watch to closed."""
    a = make_alert()
    for target in (AlertState.alert_raised, AlertState.notification_sent,
                   AlertState.acknowledged, AlertState.resolved, AlertState.closed):
        transition(a, target)
    assert a.state is AlertState.closed
    assert a.raised_at and a.notified_at and a.acknowledged_at
    assert a.resolved_at and a.closed_at


def test_timeout_shortcut_from_notification_sent():
    """An unacknowledged alert can be closed by the timeout."""
    a = make_alert(AlertState.notification_sent)
    transition(a, AlertState.closed)
    assert a.state is AlertState.closed


def test_watch_can_close_as_false_alarm():
    """A watch can close as a false alarm."""
    a = make_alert(AlertState.watch)
    transition(a, AlertState.closed)
    assert a.state is AlertState.closed


def test_cannot_skip_notification_to_acknowledge():
    """An alert cannot be acknowledged before it is notified."""
    a = make_alert(AlertState.alert_raised)
    with pytest.raises(IllegalTransition):
        transition(a, AlertState.acknowledged)


def test_cannot_resolve_without_acknowledgement():
    """An alert cannot be resolved before it is acknowledged."""
    a = make_alert(AlertState.notification_sent)
    with pytest.raises(IllegalTransition):
        transition(a, AlertState.resolved)


def test_closed_is_terminal():
    """Nothing follows closed."""
    a = make_alert(AlertState.notification_sent)
    transition(a, AlertState.closed)
    for target in AlertState:
        if target is AlertState.closed:
            continue
        with pytest.raises(IllegalTransition):
            transition(a, target)


def test_timestamps_stamped_per_state():
    """Entering a state stamps its own timestamp and not the later ones."""
    a = make_alert()
    assert a.raised_at is None
    transition(a, AlertState.alert_raised)
    assert a.raised_at is not None
    assert a.notified_at is None


@pytest.mark.parametrize("start", [AlertState.watch, AlertState.alert_raised,
                                   AlertState.notification_sent, AlertState.acknowledged,
                                   AlertState.resolved])
def test_retire_reaches_closed_through_legal_steps(start):
    """Retiring an alert reaches closed through legal steps from any open state."""
    from app.state_machine import retire

    alert = Alert(state=start)
    retire(alert, "site_deactivated")
    assert alert.state is AlertState.closed
    assert alert.close_reason == "site_deactivated"
    assert alert.closed_at is not None


def test_path_to_closed_is_shortest():
    """The path to closed is the shortest legal one."""
    from app.state_machine import path_to_closed

    assert path_to_closed(AlertState.notification_sent) == [AlertState.closed]
    assert path_to_closed(AlertState.acknowledged) == [AlertState.resolved, AlertState.closed]
    assert path_to_closed(AlertState.closed) == []


def test_every_state_has_a_transition_entry():
    """The transition table covers every state."""
    from app.state_machine import TRANSITIONS
    assert set(TRANSITIONS) == set(AlertState)


def test_every_state_can_reach_closed():
    """From any state there is a legal path to closed."""
    from app.state_machine import path_to_closed
    for state in AlertState:
        path = path_to_closed(state)
        assert path == [] if state is AlertState.closed else path[-1] is AlertState.closed


def test_no_state_moves_to_itself():
    """Moving an alert to the state it is already in is illegal."""
    for state in AlertState:
        with pytest.raises(IllegalTransition):
            transition(make_alert(state), state)


def test_transition_uses_the_given_time():
    """A transition can be stamped with an explicit time, e.g. when replaying history."""
    from datetime import UTC, datetime
    when = datetime(2026, 8, 1, 9, 30, tzinfo=UTC)
    a = transition(make_alert(), AlertState.alert_raised, when=when)
    assert a.raised_at == when


def test_illegal_transition_names_both_states():
    """The error says which move was refused."""
    with pytest.raises(IllegalTransition, match="watch -> resolved"):
        transition(make_alert(), AlertState.resolved)


def test_watch_closes_directly():
    """A watch closes in one step."""
    from app.state_machine import path_to_closed
    assert path_to_closed(AlertState.watch) == [AlertState.closed]


def test_retiring_a_closed_alert_only_sets_the_reason():
    """Retiring a closed alert changes nothing but the reason."""
    from app.state_machine import retire
    a = make_alert(AlertState.closed)
    retire(a, "site_deactivated")
    assert a.state is AlertState.closed and a.close_reason == "site_deactivated"


def test_retire_stamps_each_intermediate_state():
    """Retiring an acknowledged alert stamps both resolved and closed."""
    from app.state_machine import retire
    a = make_alert(AlertState.acknowledged)
    retire(a, "site_deactivated")
    assert a.resolved_at is not None and a.closed_at is not None
