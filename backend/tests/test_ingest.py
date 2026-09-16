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
