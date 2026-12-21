"""Prospective next-day rain evaluation. Never writes production forecasts or rankings."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import math
import time
import requests
from pathlib import Path

import pandas as pd

from collect import write_json
from engine import LAT, LON, ELEV, TZ, hourly_frame
from line26_accuracy import REFERENCE, MODELS, bounds, eligible, load, utc, valid

OUTPUT = Path("data/shadow_rain.json")
EXPERIMENTS = {"AIFS": "ecmwf_aifs025_single", "AICON": "dwd_aicon_global_native"}


def total(body, model, day):
    start, end = bounds(day)
    units = body.get("hourly_units", {})
    if body.get("utc_offset_seconds") != 0 or units.get(
            "precipitation", units.get(f"precipitation_{model}")) != "mm":
        raise ValueError("Expected UTC and mm")
    rain = hourly_frame(body, model, ["precipitation"])["precipitation"]
    # Each timestamp ends the previous hour, including the last hour at midnight.
    values = rain.reindex(pd.date_range(start, end, freq="h", inclusive="right"))
    if len(values) != 24 or not values.between(0, 200).all():
        raise ValueError("Incomplete or invalid local day")
    return round(float(values.sum()), 4)


def fetch(model, day):
    params = {"latitude": LAT, "longitude": LON, "elevation": ELEV, "models": model,
              "hourly": "precipitation", "timezone": "GMT", "precipitation_unit": "mm",
              "forecast_days": 4}
    for attempt in range(3):
        try:
            response = requests.get("https://api.open-meteo.com/v1/forecast", params=params,
                                    timeout=(15, 24), headers={"User-Agent": "AjuricabaWeatherPRO/0.1 (non-commercial research)"})
            response.raise_for_status()
            body = response.json()
            break
        except requests.RequestException as exc:
            if attempt == 2 or (exc.response is not None and exc.response.status_code < 500):
                raise
            time.sleep(2 ** (attempt + 1))
    mm = total(body, model, day)
    return {"mm": mm, "collected_utc": pd.Timestamp.now(tz="UTC").isoformat(),
            "grid": [body["latitude"], body["longitude"]]}


def usable(day, sample):
    start, _ = bounds(day)
    try:
        stamp = utc(sample["collected_utc"])
        return (stamp < start and stamp.tz_convert(TZ).date() ==
                start.tz_convert(TZ).date() - timedelta(days=1) and valid(sample["mm"]))
    except (TypeError, ValueError, KeyError):
        return False


def evaluate(history, ledger, now):
    common = []
    counts = {name: [] for name in EXPERIMENTS}
    for day, row in sorted(history["days"].items()):
        row.pop("result", None)
        ref = ledger["days"].get(day, {})
        if not eligible(day, ref, now):
            continue
        obs = ref["line26_closed_mm"]
        values = {k: v["mm"] for k, v in row["samples"].items()
                  if k in EXPERIMENTS and usable(day, v)}
        for name, value in values.items():
            counts[name].append(abs(value - obs))
        predictions = {**ref["forecast"], **values}
        row["result"] = {"l26_mm": obs, "baseline_issued_utc": ref["issued_utc"],
                         "forecast_mm": predictions,
                         "error_mm": {k: round(v - obs, 4) for k, v in predictions.items()}}
        if len(values) == len(EXPERIMENTS):
            common.append((day, predictions, obs))
    history["individual"] = {k: {"days": len(v), "mae_mm": round(sum(v)/len(v), 4) if v else None}
                             for k, v in counts.items()}
    history["common"] = {}
    for limit in (30, 60, 90):
        rows = common[-limit:]
        scores = []
        if rows:
            for name in (*MODELS, *EXPERIMENTS):
                errors = [p[name] - obs for _, p, obs in rows]
                scores.append({"model": name, "mae_mm": sum(map(abs, errors))/len(rows),
                               "rmse_mm": math.sqrt(sum(e*e for e in errors)/len(rows))})
            scores.sort(key=lambda s: (round(s["mae_mm"], 9), round(s["rmse_mm"], 9)))
        history["common"][str(limit)] = {"dates": [d for d, _, _ in rows], "scores": scores}


def main():
    ledger = load(strict=True)
    identity = {"schema": 1, "station": REFERENCE, "models": EXPERIMENTS,
                "point": [LAT, LON, ELEV]}
    history = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {**identity, "days": {}}
    if any(history.get(k) != v for k, v in identity.items()):
        raise ValueError("Preserving incompatible experimental history")
    now = pd.Timestamp.now(tz="UTC")
    day = (now.tz_convert(TZ).date() + timedelta(days=1)).isoformat()
    history["last_attempt_utc"] = now.isoformat()
    history["errors"] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {k: pool.submit(fetch, m, day) for k, m in EXPERIMENTS.items()}
        for name, job in jobs.items():
            try:
                sample = job.result()
                if not usable(day, sample):
                    raise ValueError("Outside previous local day")
                samples = history["days"].setdefault(day, {"samples": {}})["samples"]
                if name not in samples or utc(sample["collected_utc"]) > utc(samples[name]["collected_utc"]):
                    samples[name] = sample
                print(day, name, sample["mm"], "mm")
            except Exception as exc:
                history["errors"][name] = str(exc)[:400]
                print(f"::warning::{name} unavailable: {exc}")
    evaluate(history, ledger, pd.Timestamp.now(tz="UTC"))
    write_json(OUTPUT, history)


if __name__ == "__main__":
    main()
