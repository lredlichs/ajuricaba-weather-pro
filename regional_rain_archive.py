"""Hourly archive of regional rainfall observations, NOT Ajuricaba measurements.

Only fresh, explicitly homologated Panambi / Ijui readings are archived.
The rainfall amounts are rolling windows (1h and 3h), NOT additive samples.
Historical data cannot validate Ajuricaba forecast skill without local gauges.
"""
import json
from pathlib import Path

import pandas as pd

from defesa_rs_live import get_nearby
from regional_rain_context import REGIONAL_STATIONS, regional_references

ARCHIVE = Path("data/regional_observations")
STATUS = Path("data/regional_rain_status.json")
SCHEMA = 1
SOURCE = "Defesa Civil RS - Rede Hidrometeorologica"
TZ = "America/Sao_Paulo"
CODES = dict(REGIONAL_STATIONS)


def utc(value):
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp) or timestamp.tzinfo is None:
        raise ValueError("Observation must have an explicit timezone")
    return timestamp.tz_convert("UTC")


def observation_records(report, now=None):
    """Extract only valid recent regional measurements with unique station IDs."""
    if not isinstance(report, dict) or report.get("state") != "Consulta realizada":
        return []
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    entries = []
    for item in regional_references(report, now=now):
        if not item["valid"] or item["code"] not in CODES:
            continue
        when = utc(item["observed_local"])
        entries.append({
            "station_code": item["code"],
            "city": CODES[item["code"]],
            "observed_utc": when.isoformat(),
            "observed_local": when.tz_convert(TZ).isoformat(),
            "distance_km": item["distance_km"],
            "rain_1h_mm": item["rain_1h_mm"],
            "rain_3h_mm": item["rain_3h_mm"],
        })
    return entries


def read_json(path):
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Unexpected archive payload")
    return value


def save_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    path.write_text(raw, encoding="utf-8")


def append_records(records, root=ARCHIVE):
    """Merge by station and observed time; reruns must not duplicate samples."""
    grouped = {}
    for item in records:
        if item["station_code"] not in CODES:
            continue
        when = utc(item["observed_utc"])
        month = when.tz_convert(TZ).strftime("%Y-%m")
        grouped.setdefault(month, []).append(item)
    new_count = 0
    touched = []
    for month, items in grouped.items():
        file = Path(root) / (month + ".json")
        old = read_json(file)
        if old and (old.get("schema_version") != SCHEMA or
                    old.get("month_local") != month or
                    not isinstance(old.get("rows"), list)):
            raise ValueError("Unexpected archive schema: " + month)
        previous = old.get("rows", [])
        indexed = {(r["station_code"], r["observed_utc"]): r for r in previous}
        for item in items:
            key = (item["station_code"], item["observed_utc"])
            if key not in indexed:
                new_count += 1
            indexed[key] = item
        rows = sorted(indexed.values(), key=lambda r: (r["observed_utc"], r["station_code"]))
        updated = {
            "schema_version": SCHEMA, "source": SOURCE,
            "month_local": month, "rows": rows,
        }
        if updated != old:
            save_json(file, updated)
            touched.append(file.as_posix())
    return {"added": new_count, "paths": touched}


def recent_history(root=ARCHIVE, days=7, now=None):
    """Load historical, one-hour-window measurements without filling any gaps."""
    if days not in (1, 3, 7, 30):
        raise ValueError("Unsupported period")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    begin = now - pd.Timedelta(days=days)
    rows = []
    for file in sorted(Path(root).glob("????-??.json")):
        if file.stem < begin.tz_convert(TZ).strftime("%Y-%m"):
            continue
        archive = read_json(file)
        if archive.get("schema_version") != SCHEMA or not isinstance(archive.get("rows"), list):
            continue
        for row in archive["rows"]:
            if row.get("station_code") not in CODES:
                continue
            try:
                stamp = utc(row.get("observed_utc"))
                value = row.get("rain_1h_mm")
                if not begin <= stamp <= now or type(value) not in (int, float) or value < 0:
                    continue
                rows.append({
                    "station_code": row["station_code"],
                    "city": CODES[row["station_code"]],
                    "time": stamp.tz_convert(TZ),
                    "rain_1h_mm": float(value),
                })
            except (ValueError, TypeError, OverflowError):
                continue
    rows.sort(key=lambda item: (item["time"], item["station_code"]))
    return rows


def main():
    now = pd.Timestamp.now(tz="UTC")
    response = get_nearby(now=now)
    records = observation_records(response, now=now)
    result = append_records(records)
    status = {
        "checked_utc": now.isoformat(),
        "source": SOURCE,
        "state": response.get("state", "Sem resposta"),
        "nearby_station_count": response.get("station_count"),
        "valid_samples": len(records),
        "new_samples": result["added"],
        "station_codes": [r["station_code"] for r in records],
        "last_sample_utc": (max((r["observed_utc"] for r in records), default=None)),
    }
    save_json(STATUS, status)
    print(json.dumps(status, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
