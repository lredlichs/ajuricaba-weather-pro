"""Prospective daily rainfall verification against Linha 26 (SIMAGRORS064).

Forecasts are captured before the target day, then frozen. L26 is the only
scoring reference and the sole observation source.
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
from forecast_coverage import wrf_increments
from line26_archive import parse_archive
from line26_archive import METHOD as ARCHIVE_METHOD, validate_proof, fetch_archive, credentials
from weather_health import station_check, MAX_FORECAST_AGE_H, MAX_COLLECTION_AGE_H
from weather_gate import station_success
from forecast_site import LOCATION, current_site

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


def ranking_cutoff(day):
    """21:00 in Ajuricaba on the calendar day before the target day."""
    previous = pd.Timestamp(day).date() - timedelta(days=1)
    return pd.Timestamp(f"{previous} 21:00", tz=TZ).tz_convert("UTC")


def in_ranking_window(day, issued):
    cutoff = ranking_cutoff(day)
    return cutoff - MAX_FORECAST_AGE_H * H <= issued <= cutoff


def older_snapshot(day, record):
    try:
        issued = utc(record["issued_utc"])
        return ranking_cutoff(day) - issued > MAX_COLLECTION_AGE_H * H
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def valid(value, maximum=10000):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and 0 <= value <= maximum)


def empty():
    return {"schema": 3, "station": REFERENCE, "start_date": START_DATE, "days": {}}


def only_line26(data):
    """Migrate older ledgers, retaining just model forecasts and verified L26 fields.

    Legacy hourly observations, pending hours and recovery metadata are not
    retained. No former reference-station measurement can become L26 rainfall.
    """
    if not isinstance(data, dict) or not isinstance(data.get("days"), dict):
        return empty()
    schema = data.get("schema")
    legacy = schema == 1 and data.get("station") == "B843"
    if not legacy and not (schema in (2, 3) and data.get("station") == REFERENCE):
        return empty()
    result = empty()
    result["start_date"] = data.get("start_date", START_DATE)
    if data.get("updated_utc"):
        result["updated_utc"] = data["updated_utc"]
    if isinstance(data.get("station_health"), dict):
        result["station_health"] = data["station_health"]
    if not legacy and data.get("last_success_utc"):
        result["last_success_utc"] = data["last_success_utc"]
    states = data.get("collection_state", {})
    if isinstance(states, dict) and "L26" in states:
        result["collection_state"] = {"L26": states["L26"]}
    forecast_fields = {"issued_utc", "forecast", "previous_model_forecast", "wrf_archive"}
    for day, record in data["days"].items():
        if isinstance(record, dict):
            clean = {k: v for k, v in record.items()
                     if k in forecast_fields or k.startswith("forecast_source")
                     or (not legacy and k.startswith("line26_"))}
            if clean:
                result["days"][day] = clean
    return result


def load(path=PATH, strict=False):
    raw = read_json(path)
    if strict and Path(path).exists():
        if (not isinstance(raw,dict) or not isinstance(raw.get("days"),dict)
                or not ((raw.get("schema") in (2,3) and raw.get("station")==REFERENCE)
                        or (raw.get("schema")==1 and raw.get("station")=="B843"))):
            raise ValueError("Histórico inválido: arquivo preservado")
    data = only_line26(raw)
    add_archived_wrf(data, read_json(Path(path).with_name(WRF_ARCHIVE.name)))
    return data


def verified_archive(day, issued, entry, total):
    try:
        start, end = bounds(day)
        a, b = entry["start_mm"], entry["end_mm"]
        return (valid(a, 100000) and valid(b, 100000) and b >= a
                and valid(total) and valid(entry["total_mm"])
                and round(b - a, 4) == entry["total_mm"] == total
                and in_ranking_window(day, issued) and issued == utc(entry["forecast_cutoff_utc"])
                and utc(entry["run_utc"]) <= utc(entry["latest_source_modified_utc"]) <= issued < start
                and utc(entry["start_utc"]) == start and utc(entry["end_utc"]) == end)
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def add_archived_wrf(data, archive):
    """Accept an archived forecast only if its source predates the existing cutoff."""
    for day, entry in archive.items():
        try:
            record = data["days"][day]
            if entry.get("location") != record.get("forecast_source_location"):
                continue
            issued = utc(record["issued_utc"])
            forecast = record["forecast"]
            if valid(forecast.get(WRF)) or not all(valid(forecast.get(m)) for m in BASE_MODELS):
                continue
            if not verified_archive(day, issued, entry, entry["total_mm"]):
                continue
            forecast[WRF] = entry["total_mm"]
            record["wrf_archive"] = entry
        except (KeyError, ValueError, TypeError, OverflowError):
            continue


def capture_forecast(data, payload, now, *, archive=None):
    """Select the newest complete common snapshot up to 21:00, inclusive.

    Live updates stop at the cutoff. Historical replay uses the publication
    time from Git, and can supply a WRF archive with independent time proof.
    """
    now = utc(now)
    try:
        if not current_site(payload):
            return False
        issued = utc(payload["generated_utc"])
        if issued > now:
            return False
        target = (issued.tz_convert(TZ).date() + timedelta(days=1)).isoformat()
        if target < START_DATE or target < (now.tz_convert(TZ).date() - timedelta(days=1)).isoformat():
            return False
        start, end = bounds(target)
        if now > ranking_cutoff(target) or not in_ranking_window(target, issued):
            return False
        raw = pd.DataFrame(payload["comparison"]["precipitation"])
        raw.index = pd.DatetimeIndex(pd.to_datetime(raw.pop("time"), utc=True))
        if raw.index.has_duplicates:
            return False
        totals = complete_totals(raw, start, int((end-start)/H))
        if not all(valid(totals.get(m)) for m in BASE_MODELS):
            return False
        new_forecast = {m: round(totals[m], 4) for m in MODELS if valid(totals.get(m))}
        candidate = {"issued_utc": issued.isoformat(), "forecast": new_forecast,
                     "forecast_source_location": dict(LOCATION)}
        if WRF in new_forecast:
            increments = wrf_increments(payload.get("wrf"), issued.to_pydatetime())
            for t in pd.date_range(start + H, end, freq="h"):
                if t not in increments or abs(increments[t] - raw.at[t, WRF]) > 1e-6:
                    return False
        if WRF not in new_forecast and archive:
            add_archived_wrf({"days": {target: candidate}}, {target: archive.get(target, {})})
        if set(new_forecast) != set(MODELS):
            return False
        record = data["days"].setdefault(target, {})
        if record.get("issued_utc"):
            prior = utc(record["issued_utc"])
            if (in_ranking_window(target, prior) and prior >= issued
                    and all(valid(record.get("forecast", {}).get(m)) for m in MODELS)):
                return False
        for field in ("wrf_archive", "forecast_source_commit", "forecast_source_wrf"):
            record.pop(field, None)
        record.update(candidate)
        provenance = payload.get("forecast_source")
        if isinstance(provenance, dict):
            record["forecast_source"] = provenance
        else:
            record.pop("forecast_source", None)
        if valid(new_forecast.get(WRF)) and isinstance(payload.get("wrf"), dict):
            record["forecast_source_wrf"] = {k:payload["wrf"].get(k) for k in ("run_utc","collected_utc")}
        else:
            record.pop("forecast_source_wrf", None)
        return True
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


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
                "source_url": reading.get("source_url") or reading.get("url") or
                 ("https://api.weatherlink.com/v2/current/" + LINE26_UUID if "WeatherLink v2" in str(reading.get("source"))
                  else "https://www.estacoesrs.com/estacoes")}
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


def counter_source(snapshot):
    return "direct" if "WeatherLink v2" in str(snapshot.get("source")) else "public"


def counter_baselines(snapshot):
    # Subtract today's rain to reconstruct the counters at local midnight.
    return tuple(round(snapshot[k] - snapshot["rain_today_mm"], 2)
                 for k in ("rain_month_mm", "rain_year_mm"))


def reconciled_total(day, before, after):
    """Close a local day from two adjacent-day counter snapshots.

    WeatherLink's daily and monthly counters reset at local midnight, its
    yearly counter may reset at the first of a configured season month.
    Within a month both longer counters must agree. At month rollover
    require a reset month and a demonstrably continuous annual counter.
    This is a derived station total, not a separate measurement or estimate
    from a numerical weather model.
    """
    a, b = counter_snapshot(before or {}), counter_snapshot(after or {})
    if a is None or b is None or counter_source(a) != counter_source(b):
        return None
    t0, t1 = utc(a["observed_utc"]).tz_convert(TZ), utc(b["observed_utc"]).tz_convert(TZ)
    if t0.date().isoformat() != day or t1.date() != t0.date() + timedelta(days=1):
        return None
    m0, y0 = counter_baselines(a)
    m1, y1 = counter_baselines(b)
    by_month, by_year = round(m1-m0, 2), round(y1-y0, 2)
    if (t0.year, t0.month) != (t1.year, t1.month):
        # Zero on both sides cannot prove continuity, even on a dry day.
        if (m1 != 0 or y1 <= 0 or y1 < a["rain_year_mm"] or not valid(by_year, 1000)
                or by_year < a["rain_today_mm"]):
            return None
        return by_year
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
    if before is not None and counter_source(before) != counter_source(after):
        return False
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
                if counter_source(previous) != counter_source(snapshot):
                    # Preserve the same-source counter chain; the official archive
                    # can independently resolve a missing day.
                    return False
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
        if not in_ranking_window(day, issued):
            return False
        if "wrf_archive" in record and not verified_archive(
                day, issued, record["wrf_archive"], record["forecast"].get(WRF)):
            return False
        close = record["line26_close"]
        if close.get("method") == ARCHIVE_METHOD:
            total = validate_proof(close,start,end)
            return (total is not None and total == record.get("line26_closed_mm")
                    and (not valid(record.get("line26_mm"),1000) or total + 0.11 >= record["line26_mm"])
                    and set(record.get("forecast", {})) == set(MODELS)
                    and all(valid(record["forecast"].get(m)) for m in MODELS))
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


def at_l26(record):
    return record.get("forecast_source_location") == LOCATION


def ranking(data, now=None, *, legacy=False):
    now = pd.Timestamp.now(tz="UTC") if now is None else utc(now)
    scored = sorted(((d,r) for d,r in data.get("days", {}).items() if (("forecast_source_location" not in r) if legacy else at_l26(r))
                     and eligible(d,r,now)),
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


def recover_pending(data, now, api_key=None, api_secret=None, sensor_lsid=None):
    local_today = utc(now).tz_convert(TZ).date().isoformat()
    pending = [(day, rec) for day, rec in sorted(data["days"].items(), reverse=True)
               if day < local_today and rec.get("line26_complete") is not True]
    count = 0
    # Bound requests; newest pending days first and retry in future runs.
    for index, (day, rec) in enumerate(pending):
        start,end = bounds(day)
        if day != start.tz_convert(TZ).date().isoformat():
            continue
        # A raw WeatherLink export committed to GitHub can prove a double
        # reset without credentials. Apply the same parser as the API.
        path = PATH.parent / "line26_archive" / (day + ".json")
        proof = None
        if path.is_file():
            body = read_json(path)
            if isinstance(body, dict) and body.get("station_id_uuid") == LINE26_UUID:
                proof = parse_archive(body, start, end, sensor_lsid)
        if proof is None and index < 7 and api_key and api_secret:
            proof = fetch_archive(start,end,api_key,api_secret,sensor_lsid)
        total = validate_proof(proof,start,end)
        if total is None or (valid(rec.get("line26_mm"),1000) and total + 0.11 < rec["line26_mm"]):
            continue
        rec.update(line26_complete=True, line26_closed_mm=total, line26_close=proof,
                   line26_close_state="Fechado pelo histórico oficial WeatherLink")
        count += 1
    return count


def main():
    from line26_public import fetch_public
    from line26_live import get_recent_observation
    data = load(strict=True)
    now = pd.Timestamp.now(tz="UTC")
    capture_forecast(data, read_json(Path("data/latest.json")), now)
    first = max(START_DATE, (now.tz_convert(TZ).date()-timedelta(days=1)).isoformat())
    key, secret, lsid = credentials()
    public = fetch_public()
    direct = get_recent_observation(key, secret, sensor_lsid=lsid) if key and secret else {}
    now = pd.Timestamp.now(tz="UTC")
    # Prefer fresh authorized data. Keep counter chains from one source;
    # public snapshots are the fallback for prior public-counter days.
    direct_ok = station_check(direct, now)["state"] == "ok"
    line26 = direct if direct_ok else public
    current = data["days"].get(now.tz_convert(TZ).date().isoformat(), {}).get("line26_counter_snapshot")
    if current and counter_source(current) != counter_source(line26):
        matching = direct if counter_source(current) == "direct" else public
        if station_check(matching, now)["state"] in ("ok","partial"):
            line26 = matching
    accepted = ingest_line26(data, line26, now)
    recovered = recover_pending(data,now,key,secret,lsid)
    previous_success = station_success(data)
    data["updated_utc"] = pd.Timestamp.now(tz="UTC").isoformat()
    data["collection_state"] = {"L26": line26.get("state")}
    health = station_check(line26, now)
    health.update({"accepted":accepted, "archive_authorized":bool(key and secret), "recovered_days":recovered})
    if not accepted:
        health["state"] = "partial" if health["state"] == "ok" else health["state"]
    data["station_health"] = health
    data["last_success_utc"] = station_success(data) or previous_success
    write_json(PATH, data)
    print("Linha 26", line26.get("state"), health)
    print("DAILY_RECORDS", {k:{k2:v2 for k2,v2 in v.items() if k2 != "line26_close"}
                            for k,v in data["days"].items() if k >= first})
    print("RANKING", ranking(data))


if __name__ == "__main__":
    main()
