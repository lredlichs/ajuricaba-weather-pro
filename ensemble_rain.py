"""ECMWF IFS global ensemble, 51 members; independent precipitation probabilities.

Open-Meteo provides hourly interpolated accumulations ending at the timestamp.
Sum the hours for EACH member first, then count members exceeding the threshold.
No mean of deterministic forecasts, no independence assumption across hours.
Only complete 51-member periods are displayed. All windows end at local 24h.
"""
import re
import pandas as pd
from engine import LAT, LON, ELEV, TZ, fetch_json

MODEL = "ecmwf_ifs025"
URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
MEMBERS = 51
# The live API returned physically impossible -0.03/-0.07 mm values.
# Explicit conservative numerical tolerance; larger negatives remain missing.
NEGATIVE_TOLERANCE_MM = 0.1
THRESHOLDS = (1, 10, 25, 50)
H = pd.Timedelta(hours=1)


def as_utc(value):
    t = pd.Timestamp(value)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("Horário sem fuso")
    return t.tz_convert("UTC")


def member_frame(body):
    if isinstance(body, list):
        if len(body) != 1:
            raise ValueError("Resposta inesperada para uma localização")
        body = body[0]
    if body.get("utc_offset_seconds") != 0:
        raise ValueError("Ensemble deve estar em UTC")
    h = body["hourly"]
    units = body.get("hourly_units", {})
    control = "precipitation" if "precipitation" in h else "precipitation_member00"
    keys = [control] + [f"precipitation_member{i:02d}" for i in range(1, MEMBERS)]
    present = [k for k in h if re.fullmatch(r"precipitation(?:_member\d+)?", k)]
    if len(present) != MEMBERS or set(present) != set(keys):
        raise ValueError(f"Esperados 51 membros; recebidos {len(present)}")
    if any(units.get(k) != "mm" for k in keys):
        raise ValueError("Unidade de chuva ENS não confirmada")
    idx = pd.DatetimeIndex(pd.to_datetime(h["time"], utc=True))
    if idx.has_duplicates or not idx.equals(idx.floor("h")):
        raise ValueError("Horários ENS inválidos")
    data = pd.DataFrame({k: pd.to_numeric(pd.Series(h[k],index=idx),errors="coerce") for k in keys})
    tiny_negative = data.lt(0) & data.ge(-NEGATIVE_TOLERANCE_MM)
    valid = data.where(data.ge(-NEGATIVE_TOLERANCE_MM)&data.le(300)).clip(lower=0).sort_index()
    valid.attrs["quality"] = {"small_negative_corrected": int(tiny_negative.sum().sum()),
                              "large_negative_rejected": int(data.lt(-NEGATIVE_TOLERANCE_MM).sum().sum()),
                              "negative_tolerance_mm": NEGATIVE_TOLERANCE_MM}
    return valid


def probabilities(data, first, end):
    expected = pd.date_range(first+H, end, freq="h")
    if not len(expected) or data.shape[1] != MEMBERS:
        return None
    rows = data.reindex(expected)
    if not rows.notna().all().all():
        return None
    totals = rows.sum(axis=0)
    # Counts, not rounded percentages: preserve the exact ensemble denominator.
    return {"members": MEMBERS, "above": {str(mm): int(totals.gt(mm + 1e-9).sum()) for mm in THRESHOLDS}}


def build_snapshot(data, now):
    now = as_utc(now)
    local_day = now.tz_convert(TZ).normalize()
    windows = {}
    # Compact results for each possible future start hour through local midnight.
    # This also supports today's remaining-hours display as the clock advances.
    for i in range(7):
        day = local_day + pd.DateOffset(days=i)
        end = (day + pd.DateOffset(days=1)).tz_convert("UTC")
        first = max(day.tz_convert("UTC"), now.ceil("h"))
        for begin in pd.date_range(first, end-H, freq="h"):
            result = probabilities(data, begin, end)
            if result is not None:
                windows[begin.isoformat()] = result
    return {"model": MODEL, "generated_utc": now.isoformat(), "members": MEMBERS,
            "quality": data.attrs.get("quality", {}), "windows": windows,
            "state": "Dados coletados" if windows else "Sem períodos completos"}


def fetch_ensemble():
    try:
        params = {"latitude": LAT, "longitude": LON, "elevation": ELEV, "models": MODEL,
                  "hourly": "precipitation", "timezone": "GMT", "precipitation_unit": "mm",
                  "forecast_days": 8}
        frame = member_frame(fetch_json(URL, params))
        return build_snapshot(frame, pd.Timestamp.now(tz="UTC"))
    except Exception as exc:
        return {"model": MODEL, "generated_utc": pd.Timestamp.now(tz="UTC").isoformat(),
                "members": 0, "windows": {}, "state": str(exc)[:250]}


def get_probability(snapshot, first, threshold, now=None):
    try:
        now = pd.Timestamp.now(tz="UTC") if now is None else as_utc(now)
        age = now - as_utc(snapshot["generated_utc"])
        if snapshot.get("model") != MODEL or age < -pd.Timedelta(minutes=2) or age > pd.Timedelta(hours=12):
            return None
        window = snapshot["windows"][as_utc(first).isoformat()]
        count = window["above"][str(threshold)]
        if window["members"] != MEMBERS or not isinstance(count,int) or not 0 <= count <= MEMBERS:
            return None
        return 100 * count / MEMBERS
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
