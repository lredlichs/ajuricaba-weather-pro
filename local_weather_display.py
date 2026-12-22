"""Normalize independently sourced Ajuricaba observations for the home screen.

This module NEVER promotes a forecast, a nearby city, an old-day reading or an
unknown station to a local instrument measurement.
"""
import math

import pandas as pd

TZ = "America/Sao_Paulo"


def utc(value):
    try:
        stamp = pd.Timestamp(value)
        if pd.isna(stamp) or stamp.tzinfo is None:
            return None
        return stamp.tz_convert("UTC")
    except (ValueError, TypeError, OverflowError):
        return None


def number(value, minimum=-1000, maximum=1000):
    if type(value) not in (float, int) or not math.isfinite(value):
        return None
    return float(value) if minimum <= value <= maximum else None


def _today(timestamp, now):
    return timestamp is not None and timestamp.tz_convert(TZ).date() == now.tz_convert(TZ).date()


def _recent(timestamp, now, max_minutes):
    return timestamp is not None and -5 <= (now-timestamp).total_seconds()/60 <= max_minutes


def _row(source, label, code, url=None):
    return {"source": source, "label": label, "code": code, "url": url,
            "timestamp": None, "rain_today_mm": None, "temperature_c": None,
            "humidity_pct": None, "state": "Sem observação recente"}


def local_observations(weatherlink, public, now=None):
    """Return the verified local Linha 26 observation."""
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    a = _row("WeatherLink direto", "Linha 26 · Ajuricaba",
             "SIMAGRORS064", "https://www.estacoesrs.com/estacoes")
    direct = weatherlink if isinstance(weatherlink, dict) else {}
    visible = public if isinstance(public, dict) else {}

    if direct.get("station_uuid") == "2fd50acd-d02b-4b69-9214-0fa4de00f703":
        sample = utc(direct.get("observed_utc"))
        temperature_sample = utc(direct.get("temperature_observed_utc"))
        if _today(sample, now) and _recent(sample, now, 30):
            a["timestamp"] = sample.isoformat()
            a["rain_today_mm"] = number(direct.get("rain_today_mm"), 0, 1000)
        if _today(temperature_sample, now) and _recent(temperature_sample, now, 30):
            a["temperature_c"] = number(direct.get("temperature_c"), -40, 60)
            a["timestamp"] = a["timestamp"] or temperature_sample.isoformat()
            a["humidity_pct"] = number(direct.get("relative_humidity_pct"), 0, 100)
        if a["rain_today_mm"] is not None or a["temperature_c"] is not None:
            a["state"] = "Medição recente"
    # Public mirror is useful even when its measurement is no longer "live":
    # display today's rain with an explicit late timestamp, never as current.
    if a["rain_today_mm"] is None or a["temperature_c"] is None or a["humidity_pct"] is None:
        if (visible.get("station_uuid") ==
                "2fd50acd-d02b-4b69-9214-0fa4de00f703"):
            stamp = utc(visible.get("observed_utc"))
            if _today(stamp, now) and _recent(stamp, now, 24*60):
                if a["rain_today_mm"] is None:
                    a["rain_today_mm"] = number(visible.get("rain_today_mm"), 0, 1000)
                if a["temperature_c"] is None and _recent(stamp, now, 180):
                    a["temperature_c"] = number(visible.get("temperature_c"), -40, 60)
                if a["humidity_pct"] is None and _recent(stamp, now, 180):
                    a["humidity_pct"] = number(visible.get("relative_humidity_pct"), 0, 100)
                if any(a.get(k) is not None for k in
                       ("rain_today_mm", "temperature_c", "humidity_pct")):
                    a["timestamp"] = a["timestamp"] or stamp.isoformat()
                    if a["state"] == "Medição recente":
                        a["source"] = "WeatherLink direto / Estações RS"
                    else:
                        a["source"] = "Estações RS · republicação WeatherLink"
                        a["state"] = ("Leitura de hoje" if _recent(stamp, now, 180)
                                      else "Leitura de hoje atrasada")
    return [a]


def measurement_status(timestamp, now):
    """Classify the station measurement independently of GitHub persistence."""
    stamp, current = utc(timestamp), utc(now)
    if stamp is None or current is None or stamp > current:
        return "failed", "Sem medição", "—"
    age = current - stamp
    local = stamp.tz_convert(TZ)
    label = local.strftime("%H:%M" if _today(stamp, current) else "%d/%m %H:%M")
    if age <= pd.Timedelta(minutes=15):
        return "ok", "Atualizada", label
    if age <= pd.Timedelta(minutes=30):
        return "pending", "Atrasada", label
    return "failed", "Desatualizada", label
