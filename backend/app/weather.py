"""Daily weather forecasts from Open-Meteo (free, no API key).

Forecasts are cached per coordinate for an hour so the dashboard polling
every 30 s does not hit the service.
"""

import logging
import time

import httpx

from .config import settings

log = logging.getLogger("vertibottle.weather")

URL = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 3600
_cache: dict[tuple[float, float], tuple[float, list[dict]]] = {}


def _fetch(lat: float, lon: float) -> list[dict]:
    """Five daily forecasts for a point from Open-Meteo: date, high, low, rain and mean humidity."""
    res = httpx.get(URL, timeout=8, params={
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 5,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "relative_humidity_2m_mean",
    })
    res.raise_for_status()
    d = res.json()["daily"]
    return [{"date": day, "temp_max": d["temperature_2m_max"][i],
             "temp_min": d["temperature_2m_min"][i], "rain_mm": d["precipitation_sum"][i],
             "humidity": d.get("relative_humidity_2m_mean", [None] * len(d["time"]))[i]}
            for i, day in enumerate(d["time"])]


def forecast(lat: float, lon: float) -> list[dict] | None:
    """Five daily forecasts, or None when disabled or unreachable."""
    if not settings.WEATHER_ENABLED:
        return None
    key = (round(lat, 2), round(lon, 2))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        days = _fetch(lat, lon)
    except Exception:
        log.warning("weather fetch failed for %s", key, exc_info=True)
        return hit[1] if hit else None
    _cache[key] = (time.monotonic(), days)
    return days


def warnings(days: list[dict]) -> list[str]:
    """Compact warning codes for the forecast: heat:DATE:MAX for hot days, rain:DATE:MM for heavy
    rain.
    """
    out = []
    for d in days:
        if d["temp_max"] is not None and d["temp_max"] >= settings.HEAT_WARNING_C:
            out.append(f"heat:{d['date']}:{d['temp_max']:.0f}")
        if d["rain_mm"] is not None and d["rain_mm"] >= 30:
            out.append(f"rain:{d['date']}:{d['rain_mm']:.0f}")
    return out
