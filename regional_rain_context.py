"""Regional observation context for the Ajuricaba forecast.

Panambi and Ijui are neighboring observations, NOT direct Ajuricaba rain
measurements. Never replace a forecast with those observations or score skill
from different places/times.
"""
import math
import pandas as pd

REGIONAL_STATIONS = (
    ("DCRS-00023", "Panambi"),
    ("DCRS-00130", "Ijuí"),
)
MAX_AGE_MIN = 30


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return float(value)


def regional_references(report, now=None):
    """Return both explicitly identified stations, including unavailable ones."""
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    data = report.get("stations", []) if isinstance(report, dict) else []
    by_code = {item.get("code"): item for item in data if isinstance(item, dict)}
    result = []
    for code, city in REGIONAL_STATIONS:
        row = by_code.get(code, {})
        observed = row.get("observed_local")
        try:
            stamp = pd.Timestamp(observed)
            if pd.isna(stamp) or stamp.tzinfo is None:
                stamp = None
        except (TypeError, ValueError, OverflowError):
            stamp = None
        age = (now-stamp.tz_convert("UTC")).total_seconds()/60 if stamp is not None else None
        fresh = (
            row.get("state") == "Recente e homologada"
            and age is not None and -5 <= age <= MAX_AGE_MIN
        )
        one_hour = _number(row.get("rain_1h_mm")) if fresh else None
        three_hours = _number(row.get("rain_3h_mm")) if fresh else None
        rain_status = (
            "Indisponível"
            if one_hour is None else
            ("Chuva registrada" if one_hour > 0 else "Sem chuva medida")
        )
        result.append({
            "code": code,
            "city": city,
            "distance_km": _number(row.get("distance_km")),
            "observed_local": stamp.isoformat() if stamp is not None else None,
            "age_min": round(age, 1) if age is not None else None,
            "state": row.get("state", "Estação ausente na consulta"),
            "valid": one_hour is not None,
            "rain_1h_mm": one_hour,
            "rain_3h_mm": three_hours,
            "rain_status": rain_status,
        })
    return result
