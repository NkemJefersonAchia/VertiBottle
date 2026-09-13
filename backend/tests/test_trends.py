"""Tests for trend slopes and time to the band edge."""

from datetime import UTC, datetime, timedelta

from app.trends import hours_to_edge, slope_per_hour

T0 = datetime(2026, 8, 5, tzinfo=UTC)


def test_slope():
    """The slope is in units per hour and needs at least three points."""
    pts = [(T0 + timedelta(hours=h), 6.0 + 0.1 * h) for h in range(5)]
    assert abs(slope_per_hour(pts) - 0.1) < 1e-9
    assert slope_per_hour(pts[:2]) is None


def test_hours_to_edge():
    """Hours to the band edge follow the slope's direction, and a flat slope never gets there."""
    assert abs(hours_to_edge(6.0, 0.1, 5.5, 6.5) - 5) < 1e-9
    assert hours_to_edge(6.0, -0.5, 5.5, 6.5) == 1.0
    assert hours_to_edge(6.0, 0.0, 5.5, 6.5) is None


def test_falling_slope_is_negative():
    """Values going down give a negative slope."""
    pts = [(T0 + timedelta(hours=h), 1200 - 50 * h) for h in range(4)]
    assert abs(slope_per_hour(pts) + 50) < 1e-9


def test_readings_at_one_instant_have_no_slope():
    """Readings all taken at the same moment give no slope."""
    assert slope_per_hour([(T0, 6.0), (T0, 6.2), (T0, 6.4)]) is None


def test_hours_to_lower_edge():
    """A falling value reaches the bottom of the band at its current rate."""
    assert hours_to_edge(6.0, -0.25, 5.5, 6.5) == 2.0


def test_value_already_outside_has_no_time_to_edge():
    """A value already past the edge it is heading for gives no estimate."""
    assert hours_to_edge(6.8, 0.1, 5.5, 6.5) is None
    assert hours_to_edge(5.2, -0.1, 5.5, 6.5) is None


def test_value_moving_back_in_is_timed_to_the_far_edge():
    """A value outside but moving back in is timed to the opposite edge."""
    assert hours_to_edge(5.2, 0.1, 5.5, 6.5) == (6.5 - 5.2) / 0.1
    assert hours_to_edge(6.8, -0.1, 5.5, 6.5) == (6.8 - 5.5) / 0.1


def test_slope_ignores_symmetric_noise():
    """Noise that cancels out does not change the fitted slope."""
    noise = [0.05, -0.05, 0.05, -0.05, 0.0]
    pts = [(T0 + timedelta(hours=h), 6.0 + 0.2 * h + noise[h]) for h in range(5)]
    assert abs(slope_per_hour(pts) - 0.2) < 0.03
