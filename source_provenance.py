"""Open-Meteo availability metadata; not a claim about exact forecast vintage.

The provider's live forecast API can combine or lag runs. Preserve collection
time and the latest published initialization separately, without guessing when
the API does not expose it.
"""
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests

# Provider storage domains for the three explicit global model selections.
DOMAINS = {"icon_global": "dwd_icon_global", "ncep_gfs_global": "ncep_gfs025",
           "ecmwf_ifs": "ecmwf_ifs"}
BASE = "https://api.open-meteo.com/data"


def parse_metadata(body, now):
    out = {"state": "unavailable"}
    try:
        init = pd.Timestamp(body["last_run_initialisation_time"], unit="s", tz="UTC")
        available = pd.Timestamp(body["last_run_availability_time"], unit="s", tz="UTC")
        now = pd.Timestamp(now).tz_convert("UTC")
        if not (pd.notna(init) and pd.notna(available) and init <= available <= now):
            return out
        interval = body.get("update_interval_seconds")
        age = (now - available).total_seconds()
        state = "delayed" if type(interval) in (int,float) and 0 < interval <= 86400 and age > 2*interval else "reported"
        return {"state": state, "latest_published_run_utc": init.isoformat(),
                "latest_published_available_utc": available.isoformat(),
                "update_interval_seconds": interval if type(interval) is int and 0 < interval <= 86400 else None,
                "exact_forecast_run_verified": False}
    except (KeyError, ValueError, TypeError, OverflowError):
        return out


def fetch_metadata(model):
    domain = DOMAINS.get(model)
    source = f"{BASE}/{domain}/static/meta.json"
    try:
        response = requests.get(source, timeout=(3,5))
        response.raise_for_status()
        return {**parse_metadata(response.json(), pd.Timestamp.now(tz="UTC")), "metadata_url": source}
    except (requests.RequestException, ValueError, TypeError):
        return {"state": "unavailable", "metadata_url": source}


def collect_metadata(models):
    names = list(models)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(names, pool.map(fetch_metadata, names)))
