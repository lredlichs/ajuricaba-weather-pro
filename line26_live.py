"""Optional WeatherLink v2 reader for Ajuricaba Linha 26.

Requires the station owner to share API access or an applicable paid permission.
Never interpret missing/stale observations as zero rainfall.
"""
import math
import requests
import pandas as pd

STATION_UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
API_URL = "https://api.weatherlink.com/v2/current/" + STATION_UUID
RAIN_DAY = {"rainfall_daily_mm": 1.0, "rainfall_daily_in": 25.4,
            "rain_day_mm": 1.0, "rain_day_in": 25.4}
RAIN_RATE = {"rain_rate_last_mm": 1.0, "rain_rate_last_in": 25.4}


def _value(record, candidates):
    for name, factor in candidates.items():
        value = record.get(name)
        if type(value) in (float, int) and math.isfinite(value) and value >= 0:
            return round(value * factor, 2), name
    return None, None


def get_recent_observation(api_key=None, api_secret=None, now=None):
    """Read only authorized observations; unknown schema fields remain missing."""
    empty = {"source": "WeatherLink v2 - Ajuricaba Linha 26",
             "station_uuid": STATION_UUID,
             "rain_today_mm": None, "rain_rate_mm_h": None,
             "observed_utc": None}
    if not api_key or not api_secret:
        return dict(empty, state="Credenciais nao configuradas")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    try:
        response = requests.get(API_URL, params={"api-key": api_key},
                                headers={"X-Api-Secret": api_secret},
                                timeout=(5, 12))
        if response.status_code in (401, 403):
            return dict(empty, state="Acesso nao autorizado")
        response.raise_for_status()
        payload = response.json()
        candidates = []
        for sensor in payload.get("sensors", []):
            for row in sensor.get("data", []):
                if not isinstance(row, dict) or type(row.get("ts")) not in (int, float):
                    continue
                timestamp = pd.Timestamp(row["ts"], unit="s", tz="UTC")
                age = now - timestamp
                if age < -pd.Timedelta(minutes=5) or age > pd.Timedelta(hours=2):
                    continue
                amount, amount_field = _value(row, RAIN_DAY)
                rate, rate_field = _value(row, RAIN_RATE)
                if amount is not None or rate is not None:
                    candidates.append((timestamp, amount, amount_field, rate, rate_field))
        if not candidates:
            return dict(empty, state="Sem leitura recente de chuva")
        timestamp, amount, amount_field, rate, rate_field = max(candidates, key=lambda x: x[0])
        return dict(empty, state="Recente", observed_utc=timestamp.isoformat(),
                    rain_today_mm=amount, rain_rate_mm_h=rate,
                    rain_field=amount_field, rate_field=rate_field)
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        return dict(empty, state="Falha na consulta")
