"""Recover measured regional hourly rain from Defesa Civil RS public Historic API.

This is *Panambi / Ijui* data, NOT an Ajuricaba gauge.
Historic.chuva_mm is rainfall inside an hourly block. It must not be mixed
with tags_data rain_1h_mm, which is a rolling-hour accumulation.
The official API only allows its documented, exact GraphQL query and data from
the last three months; default recovery reads the last 72 hours in 24h chunks.
"""
import argparse
import json
import math
from pathlib import Path

import pandas as pd
import requests

from defesa_rs_live import URL
from regional_rain_context import REGIONAL_STATIONS

TZ = "America/Sao_Paulo"
SOURCE = "Defesa Civil RS - Historic GraphQL HOUR_1"
ARCHIVE = Path("data/regional_hourly")
STATUS = Path("data/regional_hourly_status.json")
CODES = dict(REGIONAL_STATIONS)
SCHEMA = 1

# Exact, officially documented Historic query. The API rejects altered fields.
HISTORIC_QUERY = """query Historic($stationCode: String!, $startDate: String!, $endDate: String!, $interval: QueryInterval) {
  historic(
    system: Qualle_Hidrometeorologia
    client: "casa-militar-defesa-civil-rs"
    stationCode: $stationCode
    startDate: $startDate
    endDate: $endDate
    interval: $interval
    opts: { ordenacao: ASC }
  )
}"""


def utc(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError("Timezone-aware timestamp required")
    return stamp.tz_convert("UTC")


def local_hour(value):
    """Official historic timestamps are local Brazilian time, without offset."""
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        raise ValueError("Missing historic timestamp")
    stamp = stamp.tz_localize(TZ) if stamp.tzinfo is None else stamp.tz_convert(TZ)
    return stamp


def rain_value(value):
    if type(value) not in (int, float, str):
        return None
    try:
        number = float(value)
        return round(number, 2) if math.isfinite(number) and 0 <= number <= 300 else None
    except (TypeError, ValueError):
        return None


def variables(code, start, end):
    if code not in CODES:
        raise ValueError("Unknown station code")
    start, end = utc(start).tz_convert(TZ), utc(end).tz_convert(TZ)
    if not start < end or end-start > pd.Timedelta(hours=25):
        raise ValueError("Historical query must cover at most 25 hours")
    fmt = "%Y-%m-%d %H:%M:%S"
    return {"stationCode": code, "startDate": start.strftime(fmt),
            "endDate": end.strftime(fmt), "interval": "HOUR_1"}


def parse_historic(payload, code, begin, end, now):
    """Extract observed block totals only; reject missing, partial, future hours."""
    if code not in CODES:
        raise ValueError("Unknown station code")
    if not isinstance(payload, dict) or payload.get("errors"):
        raise ValueError("Historic GraphQL returned errors")
    data = payload.get("data")
    historic = data.get("historic") if isinstance(data, dict) else None
    items = historic.get("items") if isinstance(historic, dict) else None
    if not isinstance(items, list):
        raise ValueError("Historic GraphQL returned an unexpected payload")
    begin, end, now = utc(begin), utc(end), utc(now)
    unique = {}
    for item in items:
        if not isinstance(item, dict) or item.get("codigo") != code:
            continue
        try:
            stamp = local_hour(item.get("ts"))
        except (TypeError, ValueError, OverflowError):
            continue
        t = stamp.tz_convert("UTC")
        if t.minute or t.second or not begin <= t < end:
            continue
        # A block belongs to the hour starting at ts. Do not archive a partial hour.
        if t + pd.Timedelta(hours=1, minutes=5) > now:
            continue
        amount = rain_value(item.get("chuva_mm"))
        if amount is None:
            continue
        unique[(code, t.isoformat())] = {
            "station_code": code,
            "city": CODES[code],
            "observed_utc": t.isoformat(),
            "observed_local": stamp.isoformat(),
            "rain_hour_mm": amount,
        }
    return sorted(unique.values(), key=lambda x: x["observed_utc"])


def fetch_historic(code, start, end, session=None):
    payload = {"query": HISTORIC_QUERY,
               "variables": variables(code, start, end)}
    http = session if session is not None else requests
    response = http.post(URL, json=payload, timeout=(6, 22))
    response.raise_for_status()
    return response.json()


def _read(path):
    path = Path(path)
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Invalid archive document")
    return payload


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                               indent=2) + "\n", encoding="utf-8")


def append_records(records, root=ARCHIVE):
    """Idempotent merge: station+hour uniquely identifies a historic observation."""
    grouped = {}
    for record in records:
        code = record.get("station_code")
        if code not in CODES:
            continue
        moment = utc(record["observed_utc"])
        month = moment.tz_convert(TZ).strftime("%Y-%m")
        grouped.setdefault(month, []).append(record)
    added = 0
    paths = []
    for month, new in grouped.items():
        path = Path(root) / (month + ".json")
        previous = _read(path)
        if previous and (previous.get("schema_version") != SCHEMA or
                         previous.get("month_local") != month or
                         not isinstance(previous.get("rows"), list)):
            raise ValueError("Unexpected regional hourly archive schema")
        indexed = {(x["station_code"], x["observed_utc"]): x for x in previous.get("rows", [])}
        for item in new:
            key = (item["station_code"], item["observed_utc"])
            if key not in indexed:
                added += 1
            indexed[key] = item
        result = {"schema_version": SCHEMA, "source": SOURCE,
                  "month_local": month,
                  "rows": sorted(indexed.values(),
                                 key=lambda x: (x["observed_utc"], x["station_code"]))}
        if result != previous:
            _write(path, result)
            paths.append(path.as_posix())
    return {"added": added, "paths": paths}


def recent_history(root=ARCHIVE, days=7, now=None):
    """Return measured hourly blocks, never filling gaps with rain=0."""
    if days not in (1, 3, 7, 30):
        raise ValueError("Unsupported interval")
    now = utc(now if now is not None else pd.Timestamp.now(tz="UTC"))
    since = now - pd.Timedelta(days=days)
    rows = {}
    for path in sorted(Path(root).glob("????-??.json")):
        if path.stem < since.tz_convert(TZ).strftime("%Y-%m"):
            continue
        doc = _read(path)
        if doc.get("schema_version") != SCHEMA or not isinstance(doc.get("rows"), list):
            continue
        for record in doc["rows"]:
            code = record.get("station_code")
            if code not in CODES:
                continue
            try:
                stamp = utc(record["observed_utc"])
                amount = rain_value(record.get("rain_hour_mm"))
            except (ValueError, TypeError, OverflowError):
                continue
            if since <= stamp <= now and amount is not None:
                rows[(code, stamp.isoformat())] = {
                    "station_code": code, "city": CODES[code],
                    "time": stamp.tz_convert(TZ),
                    "rain_hour_mm": amount,
                }
    return sorted(rows.values(), key=lambda x: (x["time"], x["station_code"]))


def daily_coverage(rows):
    """Return daily rainfall only when all 24 *distinct* hourly blocks exist."""
    grouped = {}
    for row in rows:
        key = (row["city"], pd.Timestamp(row["time"]).strftime("%Y-%m-%d"))
        grouped.setdefault(key, {})[pd.Timestamp(row["time"]).hour] = row["rain_hour_mm"]
    result = []
    for (city, date), hours in sorted(grouped.items(), reverse=True):
        count = len(hours)
        result.append({"city": city, "date_local": date, "observed_hours": count,
                       "rain_day_mm": round(sum(hours.values()), 2) if count == 24 else None,
                       "coverage": "Completo" if count == 24 else "Incompleto"})
    return result


def collect(days=3, now=None, session=None):
    """Fetch nearby stations in short windows and preserve older data on errors."""
    if not isinstance(days, int) or not 1 <= days <= 14:
        raise ValueError("Recovery restricted to 1 to 14 days")
    now = utc(now if now is not None else pd.Timestamp.now(tz="UTC"))
    end = now.floor("h")
    beginning = max(end-pd.Timedelta(days=days), now-pd.Timedelta(days=89))
    records, errors = [], []
    requests_ok = 0
    for code in CODES:
        cursor = beginning
        while cursor < end:
            stop = min(cursor+pd.Timedelta(hours=24), end)
            try:
                raw = fetch_historic(code, cursor, stop, session=session)
                records.extend(parse_historic(raw, code, cursor, stop, now))
                requests_ok += 1
            except (requests.RequestException, ValueError) as exc:
                errors.append({"station_code": code,
                               "start_utc": cursor.isoformat(),
                               "error": str(exc)[:250]})
            cursor = stop
    result = append_records(records)
    stamp = max((x["observed_utc"] for x in records), default=None)
    report = {"checked_utc": now.isoformat(), "source": SOURCE,
              "lookback_days": days, "requests_ok": requests_ok,
              "request_errors": errors, "valid_hourly_blocks": len(records),
              "new_hourly_blocks": result["added"], "latest_block_utc": stamp,
              "status": ("Sucesso" if not errors else
                         "Parcial" if requests_ok else "Falha de coleta")}
    _write(STATUS, report)
    return report


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--days", type=int, choices=range(1, 15), default=3,
                     metavar="1..14", help="Recover up to 14 days per run")
    args = cli.parse_args()
    result = collect(days=args.days)
    print(json.dumps(result, ensure_ascii=False))
    if result["requests_ok"] == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
