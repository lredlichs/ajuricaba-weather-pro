"""Prospective daily rainfall verification; B843 is the ONLY scoring reference.

Forecasts are captured before the target day, then frozen. The daily ledger
contains compact totals and the latest Linha 26 cumulative reading. Only the
current and previous day's hourly B843 rain are kept temporarily to bridge
WIS2 cache expiration. Missing or partial days cannot count as hits or misses.
"""
from datetime import timedelta
from pathlib import Path
import math
import pandas as pd
from collect import read_json, write_json
from rain_model_display import RAIN_MODELS, complete_totals

TZ = "America/Sao_Paulo"
PATH = Path("data/rain_accuracy.json")
MODELS = tuple(m for m, _ in RAIN_MODELS)
H = pd.Timedelta(hours=1)
START_DATE = "2026-12-14"


def utc(value):
    t = pd.Timestamp(value)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("Horário sem fuso")
    return t.tz_convert("UTC")


def bounds(day):
    start = pd.Timestamp(day, tz=TZ)
    return start.tz_convert("UTC"), (start + pd.DateOffset(days=1)).tz_convert("UTC")


def valid(value, maximum=10000):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and 0 <= value <= maximum)


def empty():
    return {"schema": 1, "station": "B843", "start_date": START_DATE, "days": {}, "pending": {}}


def load(path=PATH):
    data = read_json(path)
    if data.get("schema") == 1 and data.get("station") == "B843" and isinstance(data.get("days"), dict) and isinstance(data.get("pending"), dict):
        return data
    return empty()


def capture_forecast(data, payload, now):
    """Keep latest common complete next-day forecast before local midnight."""
    now = utc(now)
    try:
        issued = utc(payload["generated_utc"])
        if issued > now:
            return False
        target = (issued.tz_convert(TZ).date() + timedelta(days=1)).isoformat()
        if target < START_DATE or target < (now.tz_convert(TZ).date() - timedelta(days=1)).isoformat():
            return False
        start, end = bounds(target)
        if issued >= start:
            return False
        raw = pd.DataFrame(payload["comparison"]["precipitation"])
        raw.index = pd.DatetimeIndex(pd.to_datetime(raw.pop("time"), utc=True))
        if raw.index.has_duplicates:
            return False
        totals = complete_totals(raw, start, int((end-start)/H))
        if not all(valid(totals.get(m)) for m in MODELS):
            return False
        record = data["days"].setdefault(target, {})
        if record.get("issued_utc"):
            if now >= start or utc(record["issued_utc"]) >= issued:
                return False
        if record.get("forecast") and set(record["forecast"]) != set(MODELS):
            # Keep the original prospective forecast for audit; never score it
            # in the new 3-model cohort or pretend ECMWF was available earlier.
            record.setdefault("previous_model_forecast", {"issued_utc": record.get("issued_utc"),
                                                           "forecast": record["forecast"]})
        record.update(issued_utc=issued.isoformat(),
                      forecast={m: round(totals[m], 4) for m in MODELS})
        return True
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def ingest_b843(data, rows, now):
    now = utc(now)
    today = now.tz_convert(TZ).date()
    yesterday = today - timedelta(days=1)
    pending = data["pending"]
    for row in rows:
        try:
            stamp = utc(row["timestamp"])
            rain = row.get("rain_hour_mm")
            # An observation at 00:00 closes the PREVIOUS local day's last hour.
            day = (stamp - H).tz_convert(TZ).date().isoformat()
            if stamp > now or stamp != stamp.floor("h") or day < START_DATE:
                continue
            if not yesterday.isoformat() <= day <= today.isoformat() or not valid(rain, 300):
                continue
            if data["days"].get(day, {}).get("b843_complete") is True:
                continue
            pending.setdefault(day, {})[stamp.isoformat()] = round(float(rain), 3)
        except (ValueError, TypeError, KeyError):
            continue
    for day in (yesterday.isoformat(), today.isoformat()):
        if day < START_DATE:
            continue
        record = data["days"].setdefault(day, {})
        if record.get("b843_complete") is True:
            pending.pop(day, None)
            continue
        start, end = bounds(day)
        all_hours = list(pd.date_range(start + H, end, freq="h"))
        elapsed = [t for t in all_hours if t <= now]
        known = pending.get(day, {})
        available = {t: known[t.isoformat()] for t in elapsed
                     if valid(known.get(t.isoformat()), 300)}
        latest = max(available, default=None)
        complete = now >= end and len(available) == len(all_hours)
        # Partial display requires all elapsed hours up to the last observation.
        prefix = [t for t in all_hours if latest is not None and t <= latest]
        total = round(sum(available[t] for t in prefix), 3) if prefix and all(t in available for t in prefix) else None
        # Show the subtotal of verified hours separately even if an interior
        # hour is missing. It must never be scored as a complete daily total.
        partial = round(sum(available.values()), 3) if available else None
        missing = [t.isoformat() for t in elapsed if t not in available]
        record.update(b843_mm=total, b843_partial_mm=partial, b843_missing_hours=missing,
                      b843_complete=complete, b843_hours=len(available),
                      b843_expected=len(all_hours), b843_through=latest.isoformat() if latest is not None else None)
        if complete:
            pending.pop(day, None)
    for day in list(pending):
        if day < yesterday.isoformat():
            del pending[day]


def ingest_line26(data, reading, now):
    """Save the latest published daily accumulation; never call it a full day."""
    try:
        now = utc(now)
        stamp = utc(reading["observed_utc"])
        rain = reading.get("rain_today_mm")
        day = stamp.tz_convert(TZ).date().isoformat()
        if reading.get("station_uuid") != "2fd50acd-d02b-4b69-9214-0fa4de00f703":
            return False
        if not valid(rain, 1000) or day < START_DATE or stamp > now:
            return False
        record = data["days"].setdefault(day, {})
        if record.get("line26_through") and utc(record["line26_through"]) >= stamp:
            return False
        record.update(line26_mm=round(float(rain), 2), line26_through=stamp.isoformat())
        return True
    except (KeyError, TypeError, ValueError):
        return False


def eligible(day, record, now):
    """All models evaluated on exactly the same completed B843 days."""
    try:
        start, end = bounds(day)
        if utc(now) < end or record.get("b843_complete") is not True:
            return False
        issued = utc(record["issued_utc"])
        if issued >= start or issued.tz_convert(TZ).date() != (start.tz_convert(TZ).date() - timedelta(days=1)):
            return False
        if record.get("b843_hours") != int((end-start)/H) or utc(record["b843_through"]) != end:
            return False
        return (valid(record.get("b843_mm")) and set(record.get("forecast", {})) == set(MODELS)
                and all(valid(record["forecast"].get(m)) for m in MODELS))
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def is_hit(predicted, observed):
    return abs(predicted-observed) <= max(2.0, .2*observed) + 1e-9


def ranking(data, now=None):
    now = pd.Timestamp.now(tz="UTC") if now is None else utc(now)
    scored = [(d,r) for d,r in data.get("days", {}).items() if eligible(d,r,now)]
    if not scored:
        return []
    result = []
    for model,label in RAIN_MODELS:
        errors = [abs(r["forecast"][model]-r["b843_mm"]) for _,r in scored]
        hits = sum(is_hit(r["forecast"][model],r["b843_mm"]) for _,r in scored)
        result.append({"model": model, "label": label, "hits": hits, "days": len(scored),
                       "percent": 100*hits/len(scored), "mae": sum(errors)/len(scored)})
    result.sort(key=lambda r: (-r["hits"], round(r["mae"], 9), r["label"]))
    previous, position = None, 0
    for i,r in enumerate(result,1):
        score = (r["hits"], round(r["mae"],9))
        if score != previous:
            position = i
        r["rank"] = position
        previous = score
    return result


def main():
    from b843_wis2 import fetch_rows
    from line26_public import fetch_public
    data = load()
    now = pd.Timestamp.now(tz="UTC")
    capture_forecast(data, read_json(Path("data/latest.json")), now)
    first = max(START_DATE, (now.tz_convert(TZ).date()-timedelta(days=1)).isoformat())
    start, _ = bounds(first)
    rows, state = fetch_rows(start + H, now)
    ingest_b843(data, rows, now)
    line26 = fetch_public()
    ingest_line26(data, line26, pd.Timestamp.now(tz="UTC"))
    data["updated_utc"] = pd.Timestamp.now(tz="UTC").isoformat()
    data["collection_state"] = {"B843": state, "L26": line26.get("state")}
    write_json(PATH, data)
    print("B843", state, "observations", len(rows), "Linha 26", line26.get("state"))
    print("DAILY_RECORDS", {k:v for k,v in data["days"].items() if k >= first})
    print("RANKING", ranking(data))


if __name__ == "__main__":
    main()
