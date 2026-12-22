"""Open-Meteo availability metadata; not a claim about exact forecast vintage.

The provider's live forecast API can combine or lag runs. Preserve collection
time and the latest published initialization separately, without guessing when
the API does not expose it.
"""
from concurrent.futures import ThreadPoolExecutor
import time
import pandas as pd
import requests

# Provider storage domains for the three explicit global model selections.
DOMAINS = {"icon_global": "dwd_icon", "ncep_gfs_global": "ncep_gfs025",
           "ecmwf_ifs": "ecmwf_ifs"}
BASE = "https://api.open-meteo.com/data"


def timestamp(value):
    if type(value) in (float, int) or (isinstance(value, str) and value.isdigit()):
        return pd.Timestamp(int(value), unit="s", tz="UTC")
    if not isinstance(value, str):
        raise ValueError("invalid timestamp")
    return pd.Timestamp(value).tz_convert("UTC")


def parse_metadata(body, now):
    out = {"state": "unavailable"}
    try:
        init = timestamp(body["last_run_initialisation_time"])
        available = timestamp(body["last_run_availability_time"])
        now = pd.Timestamp(now).tz_convert("UTC")
        if not (pd.notna(init) and pd.notna(available) and init <= available and init <= now):
            return out
        interval = body.get("update_interval_seconds")
        age = (now - available).total_seconds()
        state = "delayed" if type(interval) in (int,float) and 0 < interval <= 86400 and age > 2*interval else "reported"
        if available > now:
            return {"state": "pending", "pending_run_utc": init.isoformat(),
                    "expected_available_utc": available.isoformat(),
                    "exact_forecast_run_verified": False}
        return {"state": state, "latest_published_run_utc": init.isoformat(),
                "latest_published_available_utc": available.isoformat(),
                "update_interval_seconds": interval if type(interval) is int and 0 < interval <= 86400 else None,
                "exact_forecast_run_verified": False}
    except (KeyError, ValueError, TypeError, OverflowError):
        return out


def fetch_metadata(model):
    domain = DOMAINS.get(model)
    source = f"{BASE}/{domain}/static/meta.json"
    result = {"state": "unavailable", "metadata_url": source}
    for attempt in range(2):
        try:
            response = requests.get(source, timeout=(3, 5))
            response.raise_for_status()
            parsed = parse_metadata(response.json(), pd.Timestamp.now(tz="UTC"))
            if parsed["state"] != "unavailable":
                return {**parsed, "metadata_url": source}
            result["reason"] = "invalid_metadata"
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            result["reason"] = f"http_{status}"
            if status < 500:
                break
        except (requests.RequestException, ValueError, TypeError) as exc:
            result["reason"] = type(exc).__name__
        if not attempt:
            time.sleep(1)
    return result


def remember_last_report(record, previous, now):
    """Keep a dated reference only, never assert it is the current run."""
    if record.get("state") not in ("unavailable", "pending") or not isinstance(previous, dict):
        return
    if previous.get("metadata_url") != record.get("metadata_url"):
        return
    try:
        run = timestamp(previous.get("latest_published_run_utc") or previous.get("last_known_run_utc"))
        if pd.Timedelta(0) <= now - run <= pd.Timedelta(hours=24):
            record["last_known_run_utc"] = run.isoformat()
    except (TypeError, ValueError, OverflowError):
        pass


def collect_metadata(models):
    names = list(models)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(names, pool.map(fetch_metadata, names)))
