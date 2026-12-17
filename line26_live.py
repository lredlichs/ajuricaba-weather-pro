"""Authorized WeatherLink v2 observations for Linha 26, Ajuricaba.

Never substitute a forecast for a station reading. Indoor temperature and
stale measurements are never presented as local outdoor conditions. The
WeatherLink API requires station access; no credentials are stored here.
"""
import math
import requests
import pandas as pd

STATION_UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
API_URL = "https://api.weatherlink.com/v2/current/" + STATION_UUID
LOCAL_TZ = "America/Sao_Paulo"
MAX_AGE = pd.Timedelta(minutes=30)

# The WeatherLink sensor catalog specifies Fahrenheit for outdoor ISS
# temperature fields and degrees C are displayed only after conversion.
# Valid CURRENT ISS structure types; do not read types 21/22 (indoor).
ISS_CURRENT_TEMPERATURE = {
    10: ("temp",),       # WeatherLink Live
    23: ("temp",),       # WeatherLink Console
    6: ("temp_out", "temp"),  # EnviroMonitor ISS
    1: ("temp_out",),   # Legacy revision A
    2: ("temp_out",),   # Legacy revision B
}
FIELDS = {
    "rain_today_mm": (("rainfall_daily_mm", 1.0), ("rainfall_daily_in", 25.4)),
    "rain_month_mm": (("rainfall_monthly_mm", 1.0), ("rainfall_monthly_in", 25.4)),
    "rain_year_mm": (("rainfall_year_mm", 1.0), ("rainfall_year_in", 25.4)),
    "rain_rate_mm_h": (("rain_rate_last_mm", 1.0), ("rain_rate_last_in", 25.4)),
    "rain_15m_mm": (("rainfall_last_15_min_mm", 1.0), ("rainfall_last_15_min_in", 25.4)),
    "rain_60m_mm": (("rainfall_last_60_min_mm", 1.0), ("rainfall_last_60_min_in", 25.4)),
}
LIMITS = {"rain_today_mm": 1000, "rain_month_mm": 5000, "rain_year_mm": 20000, "rain_rate_mm_h": 1000,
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


def _temp_celsius(row, structure):
    try:
        structure = int(structure)
    except (ValueError, TypeError):
        return None, None
    # Only use outdoor temperature from ISS current records.
    for field in ISS_CURRENT_TEMPERATURE.get(structure, ()):
        value = row.get(field)
        if type(value) in (int, float) and math.isfinite(value):
            celsius = (value - 32.0) * (5.0 / 9.0)
            if -40.0 <= celsius <= 60.0:
                return round(celsius, 1), field
    return None, None


def _empty(state):
    return {
        "state": state, "source": "WeatherLink v2 - Linha 26, Ajuricaba",
        "station_uuid": STATION_UUID, "observed_utc": None,
        "age_minutes": None, "rain_today_mm": None, "rain_month_mm": None, "rain_year_mm": None, "rain_rate_mm_h": None,
        "rain_15m_mm": None, "rain_60m_mm": None, "sensor_lsid": None,
        "source_fields": {},
        "temperature_c": None, "temperature_observed_utc": None,
        "temperature_age_minutes": None, "temperature_sensor_lsid": None,
        "temperature_source_field": None, "relative_humidity_pct": None,
    }


def current_temperature(observation, now=None):
    """Read a temperature only while its OWN timestamp is <=30 min old.

    Recheck against the display time because Streamlit may cache the API
    response for several minutes beyond its original freshness check.
    """
    if not isinstance(observation, dict):
        return None, None
    value = observation.get("temperature_c")
    when = observation.get("temperature_observed_utc")
    if type(value) not in (float, int) or not math.isfinite(value) or not (-40 <= value <= 60):
        return None, None
    try:
        stamp = pd.Timestamp(when)
        if pd.isna(stamp) or stamp.tzinfo is None:
            return None, None
        stamp = stamp.tz_convert("UTC")
        age = _now_utc(now) - stamp
        if age < -pd.Timedelta(minutes=5) or age > MAX_AGE:
            return None, None
    except (ValueError, TypeError, OverflowError):
        return None, None
    return float(value), stamp.isoformat()


def parse_current(payload, now=None, sensor_lsid=None):
    """Parse independent rainfall and outdoor temperature sensor readings."""
    now = _now_utc(now)
    if not isinstance(payload, dict) or not isinstance(payload.get("sensors"), list):
        return _empty("Resposta inesperada da API")
    if payload.get("station_id_uuid") not in (None, STATION_UUID):
        return _empty("Identificação da estação divergente")
    rain_candidates = []
    temp_candidates = []
    for sensor in payload["sensors"]:
        if not isinstance(sensor, dict) or not isinstance(sensor.get("data"), list):
            continue
        try:
            structure = int(sensor.get("data_structure_type"))
        except (ValueError,TypeError):
            continue
        if structure not in ISS_CURRENT_TEMPERATURE:
            continue
        if sensor_lsid is not None and str(sensor.get("lsid")) != str(sensor_lsid):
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
                rain_candidates.append((stamp, available, sensor.get("lsid"), metrics))
            temperature, field = _temp_celsius(row, structure)
            humidity = row.get("hum", row.get("hum_out"))
            if type(humidity) not in (int,float) or not math.isfinite(humidity) or not 0 <= humidity <= 100:
                humidity = None
            if temperature is not None:
                temp_candidates.append((stamp, temperature, sensor.get("lsid"), field, humidity))
    if not rain_candidates and not temp_candidates:
        return _empty("Sem leitura recente de temperatura ou chuva")
    result = _empty("Recente")
    # Multiple rain sensors without an authorized selection are ambiguous.
    rain_ids = {item[2] for item in rain_candidates}
    if len(rain_ids) > 1:
        rain_candidates = []
    if rain_candidates:
        stamp, _, lsid, metrics = max(rain_candidates, key=lambda item: (item[0], item[1]))
        values = {field: pair[0] for field, pair in metrics.items()}
        # Rain at an observation from the previous local day is not today's total.
        if stamp.tz_convert(LOCAL_TZ).date() != now.tz_convert(LOCAL_TZ).date():
            values["rain_today_mm"] = values["rain_month_mm"] = values["rain_year_mm"] = None
        result.update(
            observed_utc=stamp.isoformat(),
            age_minutes=round((now - stamp).total_seconds()/60, 1),
            sensor_lsid=lsid,
            source_fields={name: key for name, (_, key) in metrics.items() if key is not None},
            **values,
        )
    if len({item[2] for item in temp_candidates}) > 1:
        temp_candidates = []
    if temp_candidates:
        stamp, value, lsid, field, humidity = max(temp_candidates, key=lambda item: item[0])
        result.update(
            temperature_c=value,
            temperature_observed_utc=stamp.isoformat(),
            temperature_age_minutes=round((now - stamp).total_seconds()/60, 1),
            temperature_sensor_lsid=lsid,
            temperature_source_field=field, relative_humidity_pct=humidity,
        )
    return result


def get_recent_observation(api_key=None, api_secret=None, now=None, sensor_lsid=None):
    """Read the station only when the supplied credentials permit access."""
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
        return parse_current(response.json(), now=now, sensor_lsid=sensor_lsid)
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        # Never expose request URLs, credentials, tokens, or exception text.
        return _empty("Falha na consulta")
