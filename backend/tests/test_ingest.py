"""Unit tests for the shared ingestion checks."""


from app import ingest


def test_values_at_the_physical_limits_are_plausible():
    """The ends of each physical range are accepted."""
    for parameter, (lo, hi) in ingest.PLAUSIBLE.items():
        assert ingest.implausible(parameter, lo) is None
        assert ingest.implausible(parameter, hi) is None


def test_temperature_probe_error_codes_are_rejected():
    """85 and -127, the DS18B20 failure values, are rejected for temperatures."""
    from app.models import Parameter
    for value in (85.0, -127.0):
        assert "error code" in ingest.implausible(Parameter.water_temp, value)
    assert ingest.implausible(Parameter.humidity, 85.0) is None


def test_out_of_range_message_names_the_range():
    """The rejection says what range the value fell outside."""
    from app.models import Parameter
    assert ingest.implausible(Parameter.ph, 14.5) == "14.5 is outside the physical range 0-14"


def test_timestamps_are_normalised_to_utc():
    """Missing times become now, naive ones are taken as UTC, others are converted to UTC."""
    from datetime import UTC, datetime, timedelta, timezone

    from app.models import utcnow
    assert abs((ingest.normalise_ts(None) - utcnow()).total_seconds()) < 5
    assert ingest.normalise_ts(datetime(2026, 8, 3, 12)).tzinfo is UTC
    local = datetime(2026, 8, 3, 13, tzinfo=timezone(timedelta(hours=1)))
    assert ingest.normalise_ts(local) == datetime(2026, 8, 3, 12, tzinfo=UTC)


def test_small_clock_skew_is_allowed():
    """A node clock slightly ahead is fine; far ahead is rejected."""
    from datetime import timedelta

    from app.config import settings
    from app.models import utcnow
    skew = settings.INGEST_MAX_CLOCK_SKEW_SECONDS
    assert ingest.bad_timestamp(utcnow() + timedelta(seconds=skew - 5)) is None
    assert "future" in ingest.bad_timestamp(utcnow() + timedelta(seconds=skew + 60))


def test_readings_older_than_retention_are_rejected(monkeypatch):
    """Readings older than the retention window are refused, unless retention is off."""
    from datetime import timedelta

    from app.config import settings
    from app.models import utcnow
    monkeypatch.setattr(settings, "RETENTION_HOURS", 48)
    old = utcnow() - timedelta(hours=49)
    assert "retention" in ingest.bad_timestamp(old)
    monkeypatch.setattr(settings, "RETENTION_HOURS", 0)
    assert ingest.bad_timestamp(old) is None


def test_latest_calibration_offset_wins(seeded_db):
    """With several calibrations for a parameter, the newest offset is used."""
    from datetime import timedelta

    from app.models import Calibration, Parameter, utcnow
    from tests.conftest import get_site
    node = get_site(seeded_db, "GSS Maroua").sensor_node
    now = utcnow()
    seeded_db.add_all([
        Calibration(node_id=node.id, parameter=Parameter.ph, reference_value=7.0,
                    measured_value=6.8, done_at=now - timedelta(days=10)),
        Calibration(node_id=node.id, parameter=Parameter.ph, reference_value=7.0,
                    measured_value=7.1, done_at=now)])
    seeded_db.flush()
    assert round(ingest.calibration_offsets(seeded_db, node)[Parameter.ph], 3) == -0.1
