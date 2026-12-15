"""Prospective daily rainfall verification against Linha 26 (SIMAGRORS064).

Forecasts are captured before the target day, then frozen. L26 is the only
scoring reference. B843 stays in the ledger for independent consultation.
A cross-midnight total is reconciled from the station's own monthly and
yearly counters, with exact agreement at published precision. A partial
daily reading or an unverified rollover never enters the ranking.
"""
from datetime import timedelta
from pathlib import Path
import math
import pandas as pd
from collect import read_json, write_json
from rain_model_display import RAIN_MODELS, complete_totals
from wrf_rain import WRF

TZ = "America/Sao_Paulo"
PATH = Path("data/rain_accuracy.json")
WRF_ARCHIVE = PATH.with_name("wrf_archive.json")
MODELS = tuple(m for m, _ in RAIN_MODELS)
BASE_MODELS = tuple(m for m in MODELS if m != WRF)
H = pd.Timedelta(hours=1)
START_DATE = "2026-12-14"
REFERENCE = "SIMAGRORS064"
LINE26_UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
COUNTER_METHOD = "weatherlink-month-year-reconciliation-v1"
EVENT_THRESHOLDS = (1, 10, 25, 50)
WINDOW_DAYS = 30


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
    return {"schema": 2, "station": REFERENCE, "start_date": START_DATE, "days": {}, "pending": {}}


def load(path=PATH):
    data = read_json(path)
    if not isinstance(data.get("days"), dict) or not isinstance(data.get("pending"), dict):
        return empty()
    if data.get("schema") == 1 and data.get("station") == "B843":
        # Preserve all old forecasts, observations and source audit fields.
        # Old B843 totals do not become closed L26 totals.
        data.update(schema=2, station=REFERENCE, previous_reference="B843")
    if data.get("schema") == 2 and data.get("station") == REFERENCE:
        add_archived_wrf(data, read_json(Path(path).with_name(WRF_ARCHIVE.name)))
        return data
    return empty()


def add_archived_wrf(data, archive):
    """Accept an archived forecast only if its source predates the existing cutoff."""
    for day, entry in archive.items():
        try:
            record = data["days"][day]
            start, end = bounds(day)
            issued = utc(record["issued_utc"])
            forecast = record["forecast"]
            if valid(forecast.get(WRF)) or not all(valid(forecast.get(m)) for m in BASE_MODELS):
                continue
            if (issued != utc(entry["forecast_cutoff_utc"]) or
                    not utc(entry["run_utc"]) <= utc(entry["latest_source_modified_utc"]) <= issued < start or
                    utc(entry["start_utc"]) != start or utc(entry["end_utc"]) != end or
                    not valid(entry["total_mm"])):
                continue
            forecast[WRF] = entry["total_mm"]
            record["wrf_archive"] = entry
        except (KeyError, ValueError, TypeError, OverflowError):
            continue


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
        if not all(valid(totals.get(m)) for m in BASE_MODELS):
            return False
        record = data["days"].setdefault(target, {})
        if record.get("issued_utc"):
            if now >= start or utc(record["issued_utc"]) >= issued:
                return False
            if valid(record.get("forecast", {}).get(WRF)) and not valid(totals.get(WRF)):
                return False
        new_forecast = {m: round(totals[m], 4) for m in MODELS if valid(totals.get(m))}
        if record.get("forecast") and set(record["forecast"]) != set(new_forecast):
            # Preserve earlier captures when moving to a new model cohort.
            record.setdefault("previous_model_forecast", {"issued_utc": record.get("issued_utc"),
                                                           "forecast": record["forecast"]})
        record.pop("wrf_archive", None)
        record.update(issued_utc=issued.isoformat(), forecast=new_forecast)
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


def counter_snapshot(reading):
    """Validate counters from one identified public WeatherLink reading."""
    try:
        if reading.get("station_uuid") != LINE26_UUID:
            return None
        stamp = utc(reading["observed_utc"])
        daily, month, year = (reading.get(k) for k in
                              ("rain_today_mm", "rain_month_mm", "rain_year_mm"))
        if not (valid(daily, 1000) and valid(month, 5000) and valid(year, 20000)
                and daily <= month <= year):
            return None
        return {"station_uuid": LINE26_UUID, "observed_utc": stamp.isoformat(),
                "rain_today_mm": round(daily, 2), "rain_month_mm": round(month, 2),
                "rain_year_mm": round(year, 2),
                "source": reading.get("source") or "Estações RS / WeatherLink",
                "source_url": reading.get("source_url") or reading.get("url") or "https://www.estacoesrs.com/estacoes"}
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


def counter_baselines(snapshot):
    # Subtract today's rain to reconstruct the counters at local midnight.
    return tuple(round(snapshot[k] - snapshot["rain_today_mm"], 2)
                 for k in ("rain_month_mm", "rain_year_mm"))


def reconciled_total(day, before, after):
    """Close a local day from two adjacent-day counter snapshots.

    WeatherLink's daily and monthly counters reset at local midnight, its
    yearly counter may reset at the first of a configured season month.
    Both longer counters must agree exactly at the published precision.
    Month changes, counter resets, conflicting or missing data remain pending.
    This is a derived station total, not a separate measurement or estimate
    from a numerical weather model.
    """
    a, b = counter_snapshot(before or {}), counter_snapshot(after or {})
    if a is None or b is None:
        return None
    t0, t1 = utc(a["observed_utc"]).tz_convert(TZ), utc(b["observed_utc"]).tz_convert(TZ)
    if t0.date().isoformat() != day or t1.date() != t0.date() + timedelta(days=1):
        return None
    if (t0.year, t0.month) != (t1.year, t1.month):
        return None
    m0, y0 = counter_baselines(a)
    m1, y1 = counter_baselines(b)
    by_month, by_year = round(m1-m0, 2), round(y1-y0, 2)
    if not valid(by_month, 1000) or not valid(by_year, 1000):
        return None
    if by_month != by_year or by_month < a["rain_today_mm"]:
        return None
    return by_month


def close_line26(data, day, after, now):
    rec = data["days"].get(day)
    if not rec:
        return False
    if rec.get("line26_complete") is True:
        # Preserve a verified historical close, unless fresh counters conflict.
        old = rec.get("line26_close", {})
        if old.get("method") != COUNTER_METHOD:
            return False
    before = rec.get("line26_counter_snapshot")
    next_day = utc(after["observed_utc"]).tz_convert(TZ).date().isoformat()
    if rec.get("line26_counter_conflict") or data["days"].get(next_day, {}).get("line26_counter_conflict"):
        total = None
    else:
        total = reconciled_total(day, before, after)
    _, end = bounds(day)
    if utc(now) < end or utc(after["observed_utc"]) > utc(now):
        return False
    last = rec.get("line26_mm")
    if total is None or (valid(last, 1000) and total < last):
        if rec.get("line26_close", {}).get("method") == COUNTER_METHOD:
            rec.update(line26_complete=False, line26_closed_mm=None,
                       line26_close_state="Acumuladores divergentes; revisão necessária")
        return False
    rec.update(line26_complete=True, line26_closed_mm=total,
               line26_close_state="Fechado por acumuladores",
               line26_close={"method": COUNTER_METHOD, "start_utc": bounds(day)[0].isoformat(),
                             "end_utc": end.isoformat(), "before": before, "after": after})
    return True


def ingest_line26(data, reading, now):
    """Save the newest live reading; only checked counters close a past day."""
    try:
        now = utc(now)
        stamp = utc(reading["observed_utc"])
        rain = reading.get("rain_today_mm")
        day = stamp.tz_convert(TZ).date().isoformat()
        if reading.get("station_uuid") != LINE26_UUID:
            return False
        if not valid(rain, 1000) or day < START_DATE or stamp > now:
            return False
        record = data["days"].setdefault(day, {})
        if record.get("line26_through") and utc(record["line26_through"]) > stamp:
            return False
        snapshot = counter_snapshot(reading)
        previous = record.get("line26_counter_snapshot")
        if snapshot is not None:
            if previous is not None and counter_snapshot(previous) is not None:
                # A reset/correction inside one local day makes its baseline suspect.
                if (counter_baselines(previous) != counter_baselines(snapshot)
                        or snapshot["rain_today_mm"] < previous["rain_today_mm"]):
                    record["line26_counter_conflict"] = True
            record["line26_counter_snapshot"] = snapshot
        record.update(line26_mm=round(float(rain), 2), line26_through=stamp.isoformat())
        if snapshot is not None:
            prior_day = (stamp.tz_convert(TZ).date()-timedelta(days=1)).isoformat()
            close_line26(data, prior_day, snapshot, now)
        return True
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def eligible(day, record, now):
    """Use exactly the same verified L26 days for all four models."""
    try:
        start, end = bounds(day)
        now = utc(now)
        if now < end or record.get("line26_complete") is not True:
            return False
        issued = utc(record["issued_utc"])
        if issued >= start or issued.tz_convert(TZ).date() != (start.tz_convert(TZ).date() - timedelta(days=1)):
            return False
        close = record["line26_close"]
        if (close.get("method") != COUNTER_METHOD or utc(close["start_utc"]) != start
                or utc(close["end_utc"]) != end or utc(close["after"]["observed_utc"]) > now):
            return False
        total = reconciled_total(day, close["before"], close["after"])
        return (total is not None and total == record.get("line26_closed_mm")
                and not record.get("line26_counter_conflict")
                and (not valid(record.get("line26_mm"), 1000) or total >= record["line26_mm"])
                and set(record.get("forecast", {})) == set(MODELS)
                and all(valid(record["forecast"].get(m)) for m in MODELS))
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def event_score(pairs, threshold):
    """CSI: hits / (hits + false alarms + misses); correct dry days excluded."""
    hits = sum(p >= threshold and o >= threshold for p,o in pairs)
    false_alarms = sum(p >= threshold and o < threshold for p,o in pairs)
    misses = sum(p < threshold and o >= threshold for p,o in pairs)
    denominator = hits + false_alarms + misses
    return {"csi": hits/denominator if denominator else None, "hits": hits,
            "false_alarms": false_alarms, "misses": misses, "observed_events": hits+misses}


def ranking(data, now=None):
    now = pd.Timestamp.now(tz="UTC") if now is None else utc(now)
    scored = sorted(((d,r) for d,r in data.get("days", {}).items() if eligible(d,r,now)),
                    key=lambda item:item[0])[-WINDOW_DAYS:]
    if not scored:
        return []
    result = []
    for model,label in RAIN_MODELS:
        pairs = [(r["forecast"][model],r["line26_closed_mm"]) for _,r in scored]
        errors = [p-o for p,o in pairs]
        wet = [abs(p-o) for p,o in pairs if o >= 1]
        n = len(scored)
        result.append({"model": model, "label": label, "days": n,
                       "from_day": scored[0][0], "to_day": scored[-1][0],
                       "mae": sum(abs(x) for x in errors)/n,
                       "rmse": math.sqrt(sum(x*x for x in errors)/n),
                       "bias": sum(errors)/n, "wet_days": len(wet),
                       "wet_mae": sum(wet)/len(wet) if wet else None,
                       "events": {str(t):event_score(pairs,t) for t in EVENT_THRESHOLDS}})
    result.sort(key=lambda r: (round(r["mae"],9),round(r["rmse"],9),r["label"]))
    previous, position = None, 0
    for i,r in enumerate(result,1):
        score = (round(r["mae"],9),round(r["rmse"],9))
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
