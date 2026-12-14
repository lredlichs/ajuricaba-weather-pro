"""Daily 24-hour-lead rain audit for Ajuricaba/RS, since 2026-12-01.

Forecasters: Open-Meteo Previous Runs, per-valid-hour forecast made exactly
24 hours earlier (not a single initialization snapshot of the whole day).
Observed: ONLY complete local days of real Ajuricaba gauge measurements.
Never score against ERA5, another municipality, a model or incomplete gauges.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

START = date(2026, 12, 1)
TZ = "America/Sao_Paulo"
STATION = "B843"
MODELS = {"icon_global": "ICON", "ncep_gfs_global": "GFS", "jma_gsm": "JMA"}
API = "https://previous-runs-api.open-meteo.com/v1/forecast"
OUT = Path("data/rain_daily_backtest.json")
H = pd.Timedelta(hours=1)
END_OF_HOUR = "precipitation_previous_day1"
THRESHOLD_MM = 1.0


def valid_mm(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 500


def completed_days(now):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    last = now.tz_convert(TZ).date() - timedelta(days=1)
    if last < START:
        return []
    return [START + timedelta(days=i) for i in range((last - START).days + 1)]


def hourly_to_daily(times, values, days):
    """Require 24 exact end-of-hour samples per Brazil-local calendar day."""
    if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
        return {}
    try:
        stamps = pd.to_datetime(times, utc=True)
    except (ValueError, TypeError, OverflowError):
        return {}
    hourly = {}
    for stamp, raw in zip(stamps, values):
        if pd.isna(stamp):
            continue
        hourly[stamp] = float(raw) if valid_mm(raw) else None
    daily = {}
    for day in days:
        midnight = pd.Timestamp(day).tz_localize(TZ).tz_convert("UTC")
        ends = pd.date_range(midnight + H, periods=24, freq="h")
        points = [hourly.get(t) for t in ends]
        daily[day.isoformat()] = (round(sum(points), 3) if all(v is not None for v in points) else None)
    return daily


def request_model(model, days, session=None):
    """One small, time-bounded request per model; no optimistic missing-data zeroes."""
    if model not in MODELS or not days:
        return {}
    http = session or requests
    begin = min(days) - timedelta(days=1)
    # Query through the UTC date following the last local day to include its 00 BRT end.
    end = max(days) + timedelta(days=1)
    params = {
        "latitude": -28.2208, "longitude": -53.6736,
        "start_date": begin.isoformat(), "end_date": end.isoformat(),
        "models": model, "hourly": END_OF_HOUR, "timezone": "UTC",
        "precipitation_unit": "mm",
    }
    r = http.get(API, params=params, timeout=(8, 35),
                 headers={"User-Agent": "AjuricabaWeatherPRO/daily-rain-backtest"})
    r.raise_for_status()
    body = r.json()
    if not isinstance(body, dict) or body.get("error"):
        raise ValueError(str(body.get("reason", "Erro de resposta"))[:200] if isinstance(body, dict) else "Resposta inválida")
    hourly = body.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list) or END_OF_HOUR not in hourly:
        raise ValueError("Modelo sem precipitação 24h antes ou resposta incompleta")
    return hourly_to_daily(hourly["time"], hourly[END_OF_HOUR], days)


def b843_observed(days, root=Path("data/station_observations")):
    """Read official hourly station archives, requiring a full 24 hours of rain."""
    observations = {}
    needed = {}
    for day in days:
        start_utc = pd.Timestamp(day).tz_localize(TZ).tz_convert("UTC")
        needed[day.isoformat()] = pd.date_range(start_utc + H, periods=24, freq="h")
    all_ending = {t for stamps in needed.values() for t in stamps}
    files = sorted(Path(root).glob("????-??.json"))
    hours = {}
    for path in files:
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
            if body.get("station") != STATION or not isinstance(body.get("rows"), list):
                continue
            for row in body["rows"]:
                t = pd.Timestamp(row.get("time"))
                if t.tzinfo is None:
                    continue
                t = t.tz_convert("UTC")
                if t not in all_ending:
                    continue
                rain = row.get("precipitation")
                # Never override a valid earlier reading with invalid values.
                if valid_mm(rain):
                    hours[t] = float(rain)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    for day, stamps in needed.items():
        readings = [hours.get(t) for t in stamps]
        if all(x is not None for x in readings):
            observations[day] = {"mm": round(sum(readings), 3),
                                 "station": "INMET B843", "coverage": "24/24",
                                 "source": "INMET: arquivo de observações horárias"}
    return observations


def aggregate(days, forecast_by_model, observed, now=None, prior=None):
    """Build fair common-day scores; preserve all nulls and station provenance."""
    previous = (prior or {}).get("days", [])
    old = {r["date"]: r for r in previous if isinstance(r, dict) and "date" in r}
    rows = []
    for day in days:
        key = day.isoformat()
        earlier = old.get(key, {})
        values = {}
        for code, label in MODELS.items():
            candidate = forecast_by_model.get(code, {}).get(key)
            if candidate is None:
                candidate = earlier.get("models", {}).get(label)
            values[label] = float(candidate) if valid_mm(candidate) else None
        obs = observed.get(key)
        # Previously validated gauge records remain immutable on temporary network failure.
        if obs is None and valid_mm(earlier.get("observed_mm")) and earlier.get("station") == STATION:
            obs = {"mm": earlier["observed_mm"], "station": STATION,
                   "source": earlier.get("source", "INMET B843"),
                   "coverage": "24/24"}
        rain = obs.get("mm") if obs else None
        real = float(rain) if valid_mm(rain) else None
        comparable = real is not None and all(x is not None for x in values.values())
        errors = ({label: round(abs(value - real), 3) for label, value in values.items()}
                  if comparable else {})
        minimum = min(errors.values()) if errors else None
        winners = ([k for k, v in errors.items() if abs(v - minimum) < 1e-8]
                   if minimum is not None else [])
        rows.append({
            "date": key, "models": values, "observed_mm": real,
            "station": obs.get("station") if obs else None,
            "source": obs.get("source") if obs else None,
            "observation_coverage": obs.get("coverage") if obs else None,
            "errors_mm": errors, "best": winners[0] if len(winners) == 1 else None,
            "status": ("Comparável" if comparable else
                       "Sem medição local completa" if real is None else
                       "Previsão incompleta"),
        })
    common = [r for r in rows if r["status"] == "Comparável"]
    scores = {}
    for label in MODELS.values():
        mean_error = sum(r["errors_mm"][label] for r in common) / len(common) if common else None
        hits = sum(r["observed_mm"] >= THRESHOLD_MM and r["models"][label] >= THRESHOLD_MM for r in common)
        misses = sum(r["observed_mm"] >= THRESHOLD_MM and r["models"][label] < THRESHOLD_MM for r in common)
        false_alarms = sum(r["observed_mm"] < THRESHOLD_MM and r["models"][label] >= THRESHOLD_MM for r in common)
        scores[label] = {
            "daily_mae_mm": round(mean_error, 3) if mean_error is not None else None,
            "winning_days": sum(r["best"] == label for r in common),
            "hits": hits, "misses": misses, "false_alarms": false_alarms,
            "common_days": len(common),
        }
    timestamp = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    return {
        "schema_version": 1, "start_local": START.isoformat(),
        "generated_utc": timestamp.isoformat(),
        "method": "Open-Meteo Previous Runs: previous_day1, 24h de antecedência em cada hora válida",
        "time_basis": "Dia local 00:00-24:00 America/Sao_Paulo; precipitação termina na hora indicada",
        "observed_source_policy": "Somente pluviômetro local com 24/24 horas verificadas; nunca reanálise",
        "rain_threshold_mm": THRESHOLD_MM, "days": rows, "scores": scores,
        "common_days": len(common),
    }


def collect():
    now = pd.Timestamp.now(tz="UTC")
    days = completed_days(now)
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    model_data, failures = {}, {}
    # Incremental refresh: omit fully cached days except for the last 3 completed days.
    cache = {x.get("date"): x for x in old.get("days", []) if isinstance(x, dict)}
    for code, label in MODELS.items():
        missing = [d for d in days if
                   d >= (days[-1] - timedelta(days=2) if days else START)
                   or not valid_mm(cache.get(d.isoformat(), {}).get("models", {}).get(label))]
        if not missing:
            model_data[code] = {}
            continue
        # A single bounded query per model over the range of missing days.
        try:
            model_data[code] = request_model(code, missing)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            model_data[code] = {}
            failures[label] = str(exc)[:240]
    observed = b843_observed(days)
    out = aggregate(days, model_data, observed, now=now, prior=old)
    out["retrieval_errors"] = failures
    out["available_models"] = {
        label: sum(r["models"][label] is not None for r in out["days"])
        for label in MODELS.values()}
    out["observation_days"] = sum(r["observed_mm"] is not None for r in out["days"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "days": len(days), "forecast_coverage": out["available_models"],
        "observed_complete_days": out["observation_days"],
        "common_days": out["common_days"], "retrieval_errors": failures
    }, ensure_ascii=False), flush=True)


def probe_simagro():
    """Diagnostic-only; never ingest a default station as Ajuricaba."""
    url = "https://simagro.rs.gov.br/tabela-dados-observados"
    try:
        r = requests.get(url, timeout=(8, 22), headers={"User-Agent": "Mozilla/5.0 AjuricabaWeatherPRO"})
        text = r.text
        print(json.dumps({
            "status": r.status_code, "size": len(text),
            "forms": re.findall(r"<form[^>]*>", text, flags=re.I)[:10],
            "selects": re.findall(r"<select[^>]*>", text, flags=re.I)[:15],
            "scripts": re.findall(r"<script[^>]*src=[\"']([^\"']+)", text, flags=re.I)[-12:],
            "ajuricaba_context": [
                re.sub(r"\s+", " ", text[max(0, x.start()-220):x.end()+230])
                for x in list(re.finditer("SIMAGRORS064", text, flags=re.I))[:2]],
            "ajax_context": [
                re.sub(r"\s+", " ", text[max(0, x.start()-80):x.end()+120])
                for x in list(re.finditer(r"fetch\(|axios|datatable|/api/", text, flags=re.I))[:8]],
        }, ensure_ascii=False), flush=True)
    except requests.RequestException as exc:
        print("SIMAGRO probe error:", str(exc)[:300], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--probe-simagro", action="store_true")
    args = p.parse_args()
    probe_simagro() if args.probe_simagro else collect()
