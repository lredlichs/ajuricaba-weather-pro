"""Optional authorized WeatherLink historic rain, with exact interval coverage.

An archive is accepted only for a single unambiguous ISS sensor with every
record covering local midnight-to-midnight exactly, no overlaps or gaps.
Archives use measured incremental rain, not a numerical forecast.
"""
import math
import os

import pandas as pd
import requests

UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
URL = "https://api.weatherlink.com/v2/historic/" + UUID
METHOD = "weatherlink-historic-intervals-v1"
ARCHIVE_TYPES = {3, 4, 7, 11, 24}


def stamp(value):
    t = pd.Timestamp(value)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("timestamp")
    return t.tz_convert("UTC")


def interval_total(rows, start, end):
    """Validate coverage and sum each measured interval once."""
    try:
        cursor = stamp(start)
        end = stamp(end)
        total = 0.0
        if not isinstance(rows, list) or not rows or len(rows) > 8640:
            return None
        for row in rows:
            finish = stamp(row["end_utc"])
            duration = row["seconds"]
            value = row["mm"]
            if (type(duration) is not int or not 0 < duration <= 3600 or
                    type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= 200 or
                    finish - pd.Timedelta(seconds=duration) != cursor or finish > end):
                return None
            cursor = finish
            total += value
        return round(total, 2) if cursor == end and total <= 1000 else None
    except (ValueError, TypeError, KeyError, OverflowError):
        return None


def parse_archive(body, start, end, sensor_lsid=None):
    """Return an auditable proof, or None when sensor/coverage is ambiguous."""
    try:
        if not isinstance(body, dict) or (body.get("station_id_uuid") not in (None, UUID)):
            return None
        start, end = stamp(start), stamp(end)
        candidates = []
        for sensor in body.get("sensors", []):
            if sensor.get("data_structure_type") not in ARCHIVE_TYPES:
                continue
            lsid = sensor.get("lsid")
            if type(lsid) is not int or (sensor_lsid is not None and str(lsid) != str(sensor_lsid)):
                continue
            intervals = []
            for row in sensor.get("data", []):
                ts = row.get("ts")
                if type(ts) is not int:
                    continue
                t = pd.Timestamp(ts, unit="s", tz="UTC")
                if not start < t <= end:
                    continue
                mm = row.get("rainfall_mm")
                if mm is None and type(row.get("rainfall_in")) in (int,float):
                    mm = row["rainfall_in"] * 25.4
                intervals.append({"end_utc":t.isoformat(), "seconds":row.get("arch_int"), "mm":mm})
            intervals.sort(key=lambda r:r["end_utc"])
            total = interval_total(intervals,start,end)
            if total is not None:
                candidates.append({"method":METHOD, "station_uuid":UUID, "sensor_lsid":lsid,
                                   "start_utc":start.isoformat(), "end_utc":end.isoformat(),
                                   "source_url":URL, "intervals":intervals, "total_mm":total})
        # Do not sum, average or silently choose between multiple rain sensors.
        return candidates[0] if len(candidates) == 1 else None
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


def validate_proof(proof,start,end):
    try:
        if (proof.get("method") != METHOD or proof.get("station_uuid") != UUID
                or type(proof.get("sensor_lsid")) is not int
                or stamp(proof["start_utc"]) != stamp(start) or stamp(proof["end_utc"]) != stamp(end)):
            return None
        total = interval_total(proof.get("intervals"),start,end)
        return total if total is not None and total == proof.get("total_mm") else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def fetch_archive(start, end, api_key=None, api_secret=None, sensor_lsid=None):
    if not api_key or not api_secret:
        return None
    try:
        r = requests.get(URL, params={"api-key":api_key,"start-timestamp":int(stamp(start).timestamp()),
                                     "end-timestamp":int(stamp(end).timestamp())},
                         headers={"X-Api-Secret":api_secret}, timeout=(5,20))
        r.raise_for_status()
        return parse_archive(r.json(),start,end,sensor_lsid)
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        # No credential-bearing URLs or headers in logs.
        return None


def credentials():
    return (os.environ.get("WEATHERLINK_API_KEY"), os.environ.get("WEATHERLINK_API_SECRET"),
            os.environ.get("WEATHERLINK_RAIN_SENSOR_LSID") or None)
