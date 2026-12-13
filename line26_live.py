"""Authorized WeatherLink v2 rainfall observations for Ajuricaba Linha 26.

The UUID identifies the station, but API access still requires station permissions.
Missing/stale data is never interpreted as zero rainfall.
"""
import math
import requests
import pandas as pd

STATION_UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
API_URL = "https://api.weatherlink.com/v2/current/" + STATION_UUID
LOCAL_TZ = "America/Sao_Paulo"
MAX_AGE = pd.Timedelta(minutes=30)

# Verified WeatherLink v2 current-condition names; prefer mm to inches.
FIELDS = {
    "rain_today_mm": (("rainfall_daily_mm", 1.0), ("rainfall_daily_in", 25.4)),
    "rain_rate_mm_h": (("rain_rate_last_mm", 1.0), ("rain_rate_last_in", 25.4)),
    "rain_15m_mm": (("rainfall_last_15_min_mm", 1.0), ("rainfall_last_15_min_in", 25.4)),
    "rain_60m_mm": (("rainfall_last_60_min_mm", 1.0), ("rainfall_last_60_min_in", 25.4)),
}
LIMITS = {"rain_today_mm": 1000, "rain_rate_mm_h": 1000,
          "rain_15m_mm": 250, "rain_60m_mm": 500}


def _now_utc(now=None):
    timestamp = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    return timestamp.tz_localize("UTC") if timestamp.tzinfo is None else timestamp.tz_convert("UTC")


def _metric(row, options, maximum):
    for key, multiplier in options:
        value = row.get(key)
        if type(value) in (float, int) and math.isfinite(value):
            mm = value * multiplier
            if 0 <= mm <= maximum:
                return round(mm, 2), key
    return None, None


def _empty(state):
    return {
        "state": state, "source": "WeatherLink v2 - Linha 26, Ajuricaba",
        "station_uuid": STATION_UUID, "observed_utc": None,
        "age_minutes": None, "rain_today_mm": None, "rain_rate_mm_h": None,
        "rain_15m_mm": None, "rain_60m_mm": None, "sensor_lsid": None,
        "source_fields": {},
    }


def parse_current(payload, now=None):
    """Parse a v2 /current response. No network or credentials required."""
    now = _now_utc(now)
    if not isinstance(payload, dict) or not isinstance(payload.get("sensors"), list):
        return _empty("Resposta inesperada da API")
    candidates = []
    for sensor in payload["sensors"]:
        if not isinstance(sensor, dict) or not isinstance(sensor.get("data"), list):
            continue
        for row in sensor["data"]:
            if not isinstance(row, dict) or type(row.get("ts")) not in (int, float):
                continue
            try:
                stamp = pd.Timestamp(row["ts"], unit="s", tz="UTC")
            except (ValueError, OverflowError, TypeError):
                continue
            age = now - stamp
            if age < -pd.Timedelta(minutes=5) or age > MAX_AGE:
                continue
            metrics = {field: _metric(row, options, LIMITS[field])
                       for field, options in FIELDS.items()}
            available = sum(value is not None for value, _ in metrics.values())
            if available:
                candidates.append((stamp, available, sensor.get("lsid"), metrics))
    if not candidates:
        return _empty("Sem leitura recente de chuva")
    stamp, _, lsid, metrics = max(candidates, key=lambda item: (item[0], item[1]))
    values = {field: result[0] for field, result in metrics.items()}
    # A daily total before local midnight belongs to the previous calendar day.
    if stamp.tz_convert(LOCAL_TZ).date() != now.tz_convert(LOCAL_TZ).date():
        values["rain_today_mm"] = None
    return dict(
        _empty("Recente"), observed_utc=stamp.isoformat(),
        age_minutes=round((now - stamp).total_seconds() / 60, 1),
        sensor_lsid=lsid, source_fields={name: key for name, (_, key) in metrics.items()
                                         if key is not None},
        **values,
    )


def get_recent_observation(api_key=None, api_secret=None, now=None):
    """Read this station only when the API credentials have access to it."""
    if not api_key or not api_secret:
        return _empty("Credenciais nao configuradas")
    try:
        response = requests.get(
            API_URL, params={"api-key": api_key},
            headers={"X-Api-Secret": api_secret}, timeout=(5, 12))
        if response.status_code in (401, 403):
            return _empty("Sem permissao para esta estacao")
        if response.status_code == 429:
            return _empty("Limite temporario de consultas")
        response.raise_for_status()
        return parse_current(response.json(), now=now)
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        # Never expose request URLs, credentials, tokens, or exception text.
        return _empty("Falha na consulta")
