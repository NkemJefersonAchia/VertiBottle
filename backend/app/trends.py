"""Trend detection: is a parameter drifting toward its band edge?

A least-squares line through recent readings gives a rate of change; if
continuing at that rate would leave the band within the horizon, the
parameter is flagged before it actually goes out of band.
"""

from datetime import datetime


def slope_per_hour(points: list[tuple[datetime, float]]) -> float | None:
    """Least-squares slope of the values in units per hour, or None with fewer than three points."""
    if len(points) < 3:
        return None
    t0 = points[0][0]
    xs = [(t - t0).total_seconds() / 3600 for t, _ in points]
    ys = [v for _, v in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    var = sum((x - mx) ** 2 for x in xs)
    if var == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / var


def hours_to_edge(latest: float, slope: float, band_min: float, band_max: float) -> float | None:
    """Hours until the band edge at the current rate, or None if not heading out."""
    if slope > 0 and latest < band_max:
        return (band_max - latest) / slope
    if slope < 0 and latest > band_min:
        return (latest - band_min) / -slope
    return None
