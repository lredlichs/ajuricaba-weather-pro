"""Hourly validation shared by the lightweight Actions gate and publisher."""
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HOUR = timedelta(hours=1)
GLOBAL_MODELS = ("icon_global", "ncep_gfs_global", "ecmwf_ifs")
MODELS = (*GLOBAL_MODELS, "cptec_wrf")
FIELDS = {"temperature_2m": (-15, 55), "precipitation": (0, 200),
          "relative_humidity_2m": (0, 100), "wind_speed_10m": (0, 180),
          "wind_gusts_10m": (0, 250)}


def valid_number(value, low, high):
    return type(value) in (float, int) and math.isfinite(value) and low <= value <= high


def wrf_increments(snapshot, now):
    """Rebuild hourly rain directly from one recent CPTEC cumulative series."""
    try:
        run = datetime.fromisoformat(snapshot["run_utc"])
        collected = datetime.fromisoformat(snapshot["collected_utc"])
        values = snapshot["accumulations"]
        if not (run <= collected <= now <= run + 36 * HOUR and isinstance(values, dict)):
            return {}
        result = {}
        for key, end in values.items():
            if not isinstance(key, str) or not key.isascii() or not key.isdecimal() or len(key) > 3:
                continue
            step = int(key)
            first = values.get(str(step - 1))
            if (step > 0 and key == str(step) and valid_number(first, 0, math.inf)
                    and valid_number(end, 0, math.inf) and -1e-6 <= end - first <= 200):
                result[run + step * HOUR] = round(max(0.0, end - first), 6)
        return result
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return {}


def _coverage(rows, field, model, expected, increments=None):
    try:
        points = {}
        low, high = FIELDS.get(field, (0, 200))
        for row in rows:
            t = datetime.fromisoformat(row["time"])
            if t.tzinfo is None:
                return 0
            if t in points:
                return 0
            points[t] = row.get(model)
        return sum(valid_number(points.get(t), low, high)
                   and (increments is None or (t in increments and abs(points[t] - increments[t]) <= 1e-6))
                   for t in expected)
    except (ValueError, KeyError, TypeError, OverflowError):
        return 0


def model_checks(payload, now):
    now = now.astimezone(timezone.utc)
    start = now.replace(minute=0, second=0, microsecond=0)
    if start < now:
        start += HOUR
    local = now.astimezone(ZoneInfo("America/Sao_Paulo"))
    end = (local.replace(hour=0, minute=0, second=0, microsecond=0)
           + timedelta(days=7)).astimezone(timezone.utc)
    hours = (end - start) // HOUR
    comparison = payload.get("comparison", {})
    statuses = {}
    for model in MODELS:
        metrics = {}
        for field in (("precipitation",) if model == "cptec_wrf" else FIELDS):
            # Rain is stamped at the end of the hour.
            first = start + HOUR if field == "precipitation" else start
            times = [first + i * HOUR for i in range(hours)]
            total = len(times)
            increments = wrf_increments(payload.get("wrf"), now) if model == "cptec_wrf" else None
            valid = _coverage(comparison.get(field, []), field, model, times, increments)
            metrics[field] = {"valid": valid, "expected": total}
        complete = all(m["expected"] > 0 and m["valid"] == m["expected"] for m in metrics.values())
        any_data = any(m["valid"] for m in metrics.values())
        statuses[model] = {"state": "ok" if complete else "partial" if any_data else "missing",
                           "coverage": metrics}
    return statuses
