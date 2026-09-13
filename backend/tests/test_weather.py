"""Tests for the weather forecast and warnings."""

from app import weather
from app.config import settings
from tests.conftest import auth, get_site

DAYS = [{"date": "2026-08-09", "temp_max": 39.5, "temp_min": 26, "rain_mm": 0, "humidity": 30},
        {"date": "2026-08-10", "temp_max": 33, "temp_min": 24, "rain_mm": 42, "humidity": 70}]


def test_warnings():
    """Hot and very wet days produce heat and rain warnings."""
    assert weather.warnings(DAYS) == ["heat:2026-08-09:40", "rain:2026-08-10:42"]


def test_weather_endpoint_uses_cache(client, admin_token, seeded_db, monkeypatch):
    """Repeat weather requests are served from the cache."""
    calls = []
    monkeypatch.setattr(settings, "WEATHER_ENABLED", True)
    monkeypatch.setattr(weather, "_cache", {})
    monkeypatch.setattr(weather, "_fetch", lambda lat, lon: calls.append(1) or DAYS)
    site = get_site(seeded_db, "GSS Maroua")
    for _ in range(2):
        body = client.get(f"/api/v1/sites/{site.id}/weather", headers=auth(admin_token)).json()
    assert body["available"] and len(body["warnings"]) == 2 and calls == [1]


def test_weather_disabled(client, admin_token, seeded_db):
    """With weather off the endpoint says it is unavailable."""
    site = get_site(seeded_db, "GSS Maroua")
    body = client.get(f"/api/v1/sites/{site.id}/weather", headers=auth(admin_token)).json()
    assert body["available"] is False


def test_failed_fetch_without_cache_gives_none(monkeypatch):
    """If the forecast cannot be fetched and nothing is cached, there is no forecast."""
    def down(lat, lon):
        raise OSError("no network")
    monkeypatch.setattr(settings, "WEATHER_ENABLED", True)
    monkeypatch.setattr(weather, "_cache", {})
    monkeypatch.setattr(weather, "_fetch", down)
    assert weather.forecast(10.6, 14.3) is None


def test_failed_fetch_falls_back_to_the_old_forecast(monkeypatch):
    """If a refresh fails, the last forecast is used rather than nothing."""
    def down(lat, lon):
        raise OSError("no network")
    monkeypatch.setattr(settings, "WEATHER_ENABLED", True)
    monkeypatch.setattr(weather, "_cache", {(10.6, 14.3): (-1e9, DAYS)})
    monkeypatch.setattr(weather, "_fetch", down)
    assert weather.forecast(10.6, 14.3) == DAYS


def test_nearby_points_share_the_cache(monkeypatch):
    """Points that round to the same two decimals share one cached forecast."""
    calls = []
    monkeypatch.setattr(settings, "WEATHER_ENABLED", True)
    monkeypatch.setattr(weather, "_cache", {})
    monkeypatch.setattr(weather, "_fetch", lambda lat, lon: calls.append(1) or DAYS)
    weather.forecast(10.5912, 14.3158)
    weather.forecast(10.5904, 14.3161)
    assert len(calls) == 1


def test_missing_values_give_no_warning():
    """Days with no temperature or rain figure produce no warning."""
    day = {"date": "2026-08-12", "temp_max": None, "temp_min": None, "rain_mm": None,
           "humidity": None}
    assert weather.warnings([day]) == []


def test_heat_warning_follows_the_setting(monkeypatch):
    """The heat warning uses HEAT_WARNING_C."""
    monkeypatch.setattr(settings, "HEAT_WARNING_C", 40)
    assert not any(w.startswith("heat:") for w in weather.warnings(DAYS[:1]))
