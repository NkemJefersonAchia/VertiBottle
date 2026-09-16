"""Unit tests for the shared ingestion checks."""


from app import ingest


def test_values_at_the_physical_limits_are_plausible():
    """The ends of each physical range are accepted."""
    for parameter, (lo, hi) in ingest.PLAUSIBLE.items():
        assert ingest.implausible(parameter, lo) is None
        assert ingest.implausible(parameter, hi) is None
