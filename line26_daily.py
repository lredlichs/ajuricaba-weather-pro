"""Arquivo diário da estação SIMAGRORS064 - Linha 26, Ajuricaba.

Fonte pública: acumulados do dia publicados por Estações RS / WeatherLink.
Uma captura perto de 00h é PROVISÓRIA: os minutos finais não estão medidos.
Opcional: WeatherLink v2 Historic com acesso Pro/Pro+ e períodos completos.
Somente histórico sem lacunas tem cobertura 24/24 e entra no ranking oficial.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from line26_live import STATION_UUID, get_recent_observation
from line26_public import STATION_LABEL, fetch_public

TZ = "America/Sao_Paulo"
START = date(2026, 12, 13)
OUT = Path("data/line26_daily.json")
HISTORIC_API = f"https://api.weatherlink.com/v2/historic/{STATION_UUID}"
ARCHIVE_TYPES = {3, 4, 7, 11, 24}
MAX_HISTORY_PER_RUN = 6
MAX_SAMPLE_AGE_MINUTES = 40
FINAL_MINUTE = 40  # After 23:40 local: indicative, never a verified full day.
HOUR = pd.Timedelta(hours=1)


def utc(stamp):
    t = pd.Timestamp(stamp)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("Horário sem fuso explícito")
    return t.tz_convert("UTC")


def mm(value, maximum=12000):
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= maximum else None


def empty():
    return {"schema_version": 1, "station": STATION_LABEL,
            "station_uuid": STATION_UUID, "days": [], "samples": []}


def load(path=OUT):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
        if (not isinstance(obj, dict) or obj.get("station_uuid") != STATION_UUID
                or obj.get("station") != STATION_LABEL
                or not isinstance(obj.get("days"), list)
                or not isinstance(obj.get("samples"), list)):
            return empty()
        return obj
    except (OSError, ValueError, TypeError):
        return empty()


def sample_from(report, now, is_direct=False):
    """Strict identity, timestamp and freshness: no third-party city or old rain."""
    if not isinstance(report, dict) or report.get("station_uuid") != STATION_UUID:
        return None
    if not is_direct and report.get("station") != STATION_LABEL:
        return None
    amount = mm(report.get("rain_today_mm"))
    if amount is None:
        return None
    try:
        stamp = utc(report.get("observed_utc"))
    except (ValueError, TypeError, OverflowError):
        return None
    age = (utc(now) - stamp).total_seconds() / 60
    if not -5 <= age <= MAX_SAMPLE_AGE_MINUTES:
        return None
    local = stamp.tz_convert(TZ)
    if local.date() != utc(now).tz_convert(TZ).date():
        return None
    return {"date": local.date().isoformat(), "observed_utc": stamp.isoformat(),
            "mm": amount,
            "source": "WeatherLink v2 direto" if is_direct else
                      "Estações RS (republicação WeatherLink)"}


def save_snapshot(document, sample):
    """Idempotent snapshots; verified historical days are never overwritten."""
    if sample is None:
        return False
    previous = {r.get("observed_utc"): r for r in document["samples"]
                if isinstance(r, dict) and isinstance(r.get("observed_utc"), str)}
    old = previous.get(sample["observed_utc"])
    if old is None or (sample["source"] == "WeatherLink v2 direto"
                       and old.get("source") != "WeatherLink v2 direto"):
        previous[sample["observed_utc"]] = sample
    recent = utc(sample["observed_utc"]) - pd.Timedelta(days=35)
    document["samples"] = sorted(
        (r for r in previous.values() if utc(r["observed_utc"]) >= recent),
        key=lambda r: r["observed_utc"])
    day = sample["date"]
    candidates = [r for r in document["samples"] if r.get("date") == day]
    if not candidates:
        return True
    newest = max(candidates, key=lambda r: r["observed_utc"])
    observed_local = utc(newest["observed_utc"]).tz_convert(TZ)
    if observed_local.hour != 23 or observed_local.minute < FINAL_MINUTE:
        return True
    entry = {"date": day, "mm": newest["mm"], "coverage": "near-midnight",
             "verified": False, "source": newest["source"],
             "observed_utc": newest["observed_utc"],
             "note": f"Captura às {observed_local:%H:%M}; final do dia não verificado"}
    by_date = {r["date"]: r for r in document["days"]
               if isinstance(r, dict) and isinstance(r.get("date"), str)}
    if by_date.get(day, {}).get("coverage") != "24/24":
        by_date[day] = entry
    document["days"] = [by_date[k] for k in sorted(by_date)]
    return True


def historic_total(payload, day):
    """Total only from one sensor's gap-free archive intervals spanning 00h-24h.

    WeatherLink historic timestamps are END-of-interval. Only ISS archive
    structures and documented rainfall_mm / rainfall_in values are accepted.
    Never sum two sensors or silently assume an absent archive interval.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("sensors"), list):
        return None
    if payload.get("station_uuid") not in (None, STATION_UUID):
        return None
    start = pd.Timestamp(day).tz_localize(TZ).tz_convert("UTC")
    end = pd.Timestamp(day + timedelta(days=1)).tz_localize(TZ).tz_convert("UTC")
    seconds = int((end - start).total_seconds())
    if seconds != 86400:
        return None  # No inferred totals on a 23/25-hour DST day.
    for sensor in payload["sensors"]:
        if not isinstance(sensor, dict) or sensor.get("data_structure_type") not in ARCHIVE_TYPES:
            continue
        intervals = {}
        for row in sensor.get("data", []):
            if not isinstance(row, dict):
                continue
            try:
                arch = row.get("arch_int")
                ts = row.get("ts")
                if type(arch) not in (int, float) or type(ts) not in (int, float):
                    continue
                if not 60 <= arch <= 3600 or int(arch) != arch:
                    continue
                timestamp = pd.Timestamp(ts, unit="s", tz="UTC")
                if not start < timestamp <= end:
                    continue
                rain = mm(row.get("rainfall_mm"), 500)
                if rain is None:
                    inches = mm(row.get("rainfall_in"), 20)
                    rain = inches * 25.4 if inches is not None else None
                if rain is None:
                    continue
                intervals[timestamp] = (int(arch), rain)
            except (ValueError, TypeError, OverflowError):
                continue
        cursor, total = start, 0.0
        for timestamp, (duration, rain) in sorted(intervals.items()):
            if timestamp - pd.Timedelta(seconds=duration) != cursor:
                break
            total += rain
            cursor = timestamp
        if cursor == end and mm(total) is not None:
            return {"date": day.isoformat(), "mm": round(total, 3),
                    "coverage": "24/24", "verified": True,
                    "source": "WeatherLink v2 Historic (ISS)",
                    "observed_utc": end.isoformat(),
                    "note": f"Arquivos ISS completos: {seconds // 3600} horas"}
    return None


def fetch_historic_day(day, api_key, api_secret, session=None):
    """One (start,end] request of at most 24 h, authenticated and permissioned."""
    start = pd.Timestamp(day).tz_localize(TZ).tz_convert("UTC")
    end = pd.Timestamp(day + timedelta(days=1)).tz_localize(TZ).tz_convert("UTC")
    http = requests if session is None else session
    res = http.get(
        HISTORIC_API,
        params={"api-key": api_key, "start-timestamp": int(start.timestamp()),
                "end-timestamp": int(end.timestamp())},
        headers={"X-Api-Secret": api_secret,
                 "User-Agent": "AjuricabaWeatherPRO/Linha26History"},
        timeout=(5, 25))
    res.raise_for_status()
    return historic_total(res.json(), day)


def store_verified(document, record):
    if record is None or record.get("coverage") != "24/24":
        return False
    by_date = {r["date"]: r for r in document["days"] if isinstance(r, dict)
               and isinstance(r.get("date"), str)}
    by_date[record["date"]] = record
    document["days"] = [by_date[k] for k in sorted(by_date)]
    return True


def collect(now=None, path=OUT, session=None, history_only=False):
    now = utc(now or pd.Timestamp.now(tz="UTC"))
    doc = load(path)
    issues = []
    sample = None
    api_key = os.environ.get("WEATHERLINK_API_KEY", "")
    api_secret = os.environ.get("WEATHERLINK_API_SECRET", "")
    if not history_only:
        direct = get_recent_observation(api_key, api_secret, now=now) if api_key and api_secret else {}
        public = fetch_public(now=now, session=session)
        direct_sample = sample_from(direct, now, is_direct=True)
        public_sample = sample_from(public, now)
        # A more recent timestamp wins; direct WeatherLink breaks exact ties.
        if direct_sample and public_sample:
            sample = max((direct_sample, public_sample),
                         key=lambda r: (r["observed_utc"],
                                        r["source"] == "WeatherLink v2 direto"))
        else:
            sample = direct_sample or public_sample
        save_snapshot(doc, sample)
    if api_key and api_secret:
        last_day = now.tz_convert(TZ).date() - timedelta(days=1)
        targets = [START + timedelta(days=i)
                   for i in range(max(0, (last_day - START).days + 1))]
        already = {r.get("date") for r in doc["days"] if isinstance(r, dict)
                   and r.get("coverage") == "24/24"}
        missing = [d for d in reversed(targets) if d.isoformat() not in already]
        for day in missing[:MAX_HISTORY_PER_RUN]:
            try:
                data = fetch_historic_day(day, api_key, api_secret, session=session)
                if data is None:
                    issues.append(f"{day}: histórico sem cobertura contínua")
                else:
                    store_verified(doc, data)
            except requests.HTTPError as err:
                status = err.response.status_code if err.response is not None else None
                issues.append(f"{day}: WeatherLink HTTP {status}")
                if status in (401, 403, 429):
                    break
            except (requests.RequestException, ValueError, TypeError) as err:
                issues.append(f"{day}: {type(err).__name__}")
    doc["checked_utc"] = now.isoformat()
    doc["last_sample_utc"] = sample["observed_utc"] if sample else doc.get("last_sample_utc")
    doc["last_sample_mm"] = sample["mm"] if sample else doc.get("last_sample_mm")
    doc["history_access"] = ("Configurado" if api_key and api_secret else
                             "Não configurado (histórico requer WeatherLink Pro/Pro+)")
    doc["state"] = ("Amostra recebida" if sample else
                    "Sem amostra recente" if not history_only else "Histórico consultado quando autorizado")
    doc["issues"] = issues[:12]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2,
                                    allow_nan=False) + "\n", encoding="utf-8")
    return {"state": doc["state"], "sample": sample,
            "verified_days": sum(r.get("coverage") == "24/24" for r in doc["days"]),
            "provisional_days": sum(r.get("coverage") == "near-midnight" for r in doc["days"]),
            "issues": issues}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(collect(history_only=args.history_only),
                     ensure_ascii=False, allow_nan=False))
