"""Read the official INMET B843 hourly BUFR messages from the public WIS2 cache.

Only this station and explicitly bounded time windows are read. Successful
objects are cached in memory by S3 key and ETag. No credentials are needed,
and missing measurements are never zeroed.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from datetime import datetime, timezone
from tempfile import TemporaryFile
from urllib.parse import quote
import math
import re
import xml.etree.ElementTree as ET

import pandas as pd
import requests

STATION = "B843"
WIGOS = "0-76-0-4300208000000644"
BASE = "https://wis2globalcache.s3.us-east-1.amazonaws.com/"
PREFIX = "data/br-inmet/data/core/weather/surface-based-observations/synop/WIGOS_" + WIGOS + "_"
TZ = "America/Sao_Paulo"
SOURCE = "INMET via WIS2 · NOAA / Met Office"
HEADERS = {"User-Agent": "AjuricabaWeatherPRO/1.0 public station observations"}
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
HOUR = pd.Timedelta(hours=1)
MAX_AGE_MIN = 120


def _now(now=None):
    t = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _stamp(key):
    m = re.fullmatch(re.escape(PREFIX) + r"(\d{8}T\d{6})\.bufr4", key or "")
    if not m:
        return None
    try:
        t = pd.Timestamp(datetime.strptime(m.group(1), "%Y%m%dT%H%M%S"), tz="UTC")
        return t if t == t.floor("h") else None
    except (ValueError, OverflowError):
        return None


def _number(x, lower, upper):
    try:
        return float(x) if x is not None and math.isfinite(x) and lower <= x <= upper else None
    except (TypeError, ValueError):
        return None


def _empty(state):
    return {"station": STATION, "wigos": WIGOS, "source": SOURCE, "state": state,
            "observed_utc": None, "temperature_c": None, "humidity_pct": None,
            "rain_hour_mm": None, "rain_today_mm": None, "valid_hours": 0,
            "expected_hours": 0, "pressure_hpa": None, "dewpoint_c": None}


def _decode(body, key):
    # Import lazily so a missing native dependency cannot take down Linha 26 or forecasts.
    from eccodes import (codes_bufr_new_from_file, codes_get, codes_is_missing,
                         codes_release, codes_set)

    with TemporaryFile() as f:
        f.write(body)
        f.seek(0)
        h = codes_bufr_new_from_file(f)
        if h is None:
            raise ValueError("BUFR vazio")
        try:
            codes_set(h, "unpack", 1)
            def v(name):
                try:
                    return None if codes_is_missing(h, name) else codes_get(h, name)
                except Exception:
                    return None

            identity = "-".join(str(v(k)) for k in
                                ("wigosIdentifierSeries", "wigosIssuerOfIdentifier",
                                 "wigosIssueNumber", "wigosLocalIdentifierCharacter"))
            if v("numberOfSubsets") != 1 or identity != WIGOS:
                raise ValueError("Identidade B843 não confirmada")
            dt = pd.Timestamp(datetime(*(int(v(k)) for k in
                              ("year", "month", "day", "hour", "minute")), tzinfo=timezone.utc))
            if dt != _stamp(key):
                raise ValueError("Horário do BUFR não corresponde ao arquivo")
            # The unranked keys resolve to the final, missing occurrence. Use the
            # first surface descriptors verified against the B843 live messages.
            temp = _number(v("#1#airTemperature"), 233.15, 333.15)
            dew = _number(v("#1#dewpointTemperature"), 193.15, 333.15)
            pressure = _number(v("#1#nonCoordinatePressure"), 80000, 110000)
            # The eighth timePeriod precedes the first precipitation descriptor
            # in the validated INMET SYNOP template; require a 60-minute period.
            rain = (_number(v("#1#totalPrecipitationOrTotalWaterEquivalent"), 0, 300)
                    if v("#8#timePeriod") == -60 else None)
            return {"timestamp": dt, "temperature_c": round(temp - 273.15, 1) if temp is not None else None,
                    "humidity_pct": _number(v("#1#relativeHumidity"), 0, 100),
                    "rain_hour_mm": rain,
                    "pressure_hpa": round(pressure / 100, 1) if pressure is not None else None,
                    "dewpoint_c": round(dew - 273.15, 1) if dew is not None else None}
        finally:
            codes_release(h)


def _download(key, etag):
    r = requests.get(BASE + quote(key, safe="/"), headers=HEADERS, timeout=(5, 8))
    r.raise_for_status()
    if not r.content or len(r.content) > 100000:
        raise ValueError("Tamanho BUFR inesperado")
    return _decode(r.content, key)


@lru_cache(maxsize=32)
def _cached_object(key, etag):
    # A new ETag forces a new decode; failed downloads are never cached.
    return _download(key, etag)


def summarize(rows, now=None):
    now = _now(now)
    midnight = now.tz_convert(TZ).normalize().tz_convert("UTC")
    accepted = {}
    for row in rows:
        try:
            stamp = pd.Timestamp(row["timestamp"])
            if stamp.tzinfo is not None and midnight <= stamp <= now and stamp == stamp.floor("h"):
                accepted[stamp.tz_convert("UTC")] = row
        except (KeyError, TypeError, ValueError):
            continue
    if not accepted:
        return _empty("Sem medição disponível hoje")
    latest = max(accepted)
    last = accepted[latest]
    expected = list(pd.date_range(midnight + HOUR, latest, freq="h"))
    values = [_number(accepted[t].get("rain_hour_mm"), 0, 300) for t in expected if t in accepted]
    good = [n for n in values if n is not None]
    age = (now - latest).total_seconds() / 60
    out = _empty("Leitura horária recente" if age <= MAX_AGE_MIN else "Leitura horária atrasada")
    out.update(observed_utc=latest.isoformat(), expected_hours=len(expected), valid_hours=len(good),
               rain_today_mm=round(sum(good), 1) if expected and len(good) == len(expected) else None)
    if age <= MAX_AGE_MIN:
        for k, lo, hi in (("temperature_c", -40, 60), ("humidity_pct", 0, 100),
                          ("rain_hour_mm", 0, 300), ("pressure_hpa", 800, 1100), ("dewpoint_c", -80, 60)):
            out[k] = _number(last.get(k), lo, hi)
    return out


def fetch_rows(begin, end, session=None, loader=None):
    """Read a bounded window of this station, using the validated BUFR decoder."""
    begin, end = _now(begin), _now(end)
    if end < begin or end - begin > pd.Timedelta(days=2):
        return [], "Intervalo WIS2 inválido"
    client = session if session is not None else requests
    load = loader if loader is not None else _cached_object
    try:
        r = client.get(BASE, params={"list-type": "2", "prefix": PREFIX, "max-keys": 1000},
                       headers=HEADERS, timeout=(5, 10))
        r.raise_for_status()
        root = ET.fromstring(r.content)
        if root.tag != "{" + NS["s"] + "}ListBucketResult" or root.findtext("s:IsTruncated", namespaces=NS) != "false":
            return [], "Catálogo WIS2 incompleto"
        selected = {}
        for item in root.findall("s:Contents", NS):
            key = item.findtext("s:Key", namespaces=NS)
            dt = _stamp(key)
            if dt is not None and begin <= dt <= end:
                etag = item.findtext("s:ETag", namespaces=NS)
                selected[dt] = (key, etag)
        if not selected:
            return [], "Sem medição disponível"

        def safe_read(pair):
            key, etag = pair
            try:
                row = load(key, etag)
                return row if row and row.get("timestamp") == _stamp(key) else None
            except Exception:
                # Failed/corrupt/missing files are omitted, never treated as 0 mm.
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = [row for row in pool.map(safe_read, selected.values()) if row is not None]
        if not rows:
            return [], "Arquivos WIS2 indisponíveis ou não decodificados"
        return rows, "Dados coletados"
    except (requests.RequestException, ET.ParseError, ValueError, TypeError, OSError):
        return [], "Consulta pública WIS2 indisponível"


def fetch_b843(now=None, session=None, loader=None):
    """Live dashboard: current local day, no writes."""
    now = _now(now)
    midnight = now.tz_convert(TZ).normalize().tz_convert("UTC")
    rows, state = fetch_rows(midnight, now, session=session, loader=loader)
    return summarize(rows, now=now) if rows else _empty(state)
