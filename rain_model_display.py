"""Rain forecasts as independent ICON, GFS, ECMWF and WRF totals.

The raw model comparison already carries hourly rainfall in mm, timestamped
at the END of each one-hour interval (UTC internally, local timezone in UI).
This module never averages the models or silently fills missing hours with zero.
"""
from __future__ import annotations

import math

import pandas as pd

from operational import ICON, GFS, ECMWF
from wrf_rain import WRF

RAIN_MODELS = ((ICON, "ICON"), (GFS, "GFS"), (ECMWF, "ECMWF"), (WRF, "WRF"))
HOUR = pd.Timedelta(hours=1)
TZ = "America/Sao_Paulo"


def forecast_issued_label(record):
    """Compact local label for the forecast snapshot used in the ranking.

    ``issued_utc`` is when the daily-comparison forecast was captured. An
    absent, naive or invalid timestamp yields no label rather than a guess.
    """
    try:
        stamp = pd.Timestamp(record.get("issued_utc"))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return ""
    if pd.isna(stamp) or stamp.tzinfo is None:
        return ""
    return "Prev. " + stamp.tz_convert(TZ).strftime("%d/%m %H:%M")


def hourly_model_rain(raw, first, hours):
    """Hourly rain ending at first+1h through first+hours, no interpolation."""
    if hours < 0:
        raise ValueError("hours must not be negative")
    times = pd.date_range(pd.Timestamp(first) + HOUR, periods=hours, freq="h")
    output = pd.DataFrame(index=times)
    source = raw if isinstance(raw, pd.DataFrame) else pd.DataFrame()
    for model, _ in RAIN_MODELS:
        if model in source:
            readings = pd.to_numeric(source[model], errors="coerce").reindex(times)
            output[model] = readings.where(readings.ge(0) & readings.le(200))
        else:
            output[model] = float("nan")
    return output


def complete_totals(raw, first, hours):
    """Return totals in mm, or None if any requested hour is missing.

    A nonzero partial total must never be mistaken for a complete local day.
    A genuine complete 0 mm total is valid.
    """
    values = hourly_model_rain(raw, first, hours)
    totals = {}
    for model, _ in RAIN_MODELS:
        series = values[model]
        totals[model] = (float(series.sum()) if hours > 0 and
                         len(series) == hours and series.notna().all() else None)
    return totals


def high_outlier(totals):
    """Flag a substantial isolated high forecast; never drop or reweight it.

    This is a UI-only screening heuristic, not a validated skill/accuracy score.
    Require at least three complete model totals and a leader at least 20 mm above the second
    highest and at least 1.75x the second highest.
    """
    if not isinstance(totals, dict):
        return None
    pairs = []
    for model, _ in RAIN_MODELS:
        value = totals.get(model)
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            continue
        pairs.append((model, float(value)))
    if len(pairs) < 3:
        return None
    pairs.sort(key=lambda pair: pair[1])
    (model, high), (_, second) = pairs[-1], pairs[-2]
    return model if high - second >= 20 and high >= 1.75 * second else None
