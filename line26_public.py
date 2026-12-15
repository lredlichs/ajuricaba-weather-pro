"""Public, read-only Linha 26 observations as republished by Estacoes RS.

This is a secondary, non-official display source: the website attributes the
station measurements to WeatherLink. No authentication bypass. Only the
explicitly identified Ajuricaba SIMAGRORS064/UUID is ever accepted.
Missing, invalid, off-date or future records cannot become a measurement today.
No data from another city is used as a local observation.
"""
from html.parser import HTMLParser
import math
import re

import pandas as pd
import requests

STATION_UUID = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
STATION_LABEL = "SIMAGRORS064-FETAG-LINHA 26"
PUBLIC_URL = "https://www.estacoesrs.com/estacoes"
TZ = "America/Sao_Paulo"
MAX_FUTURE_MINUTES = 5
# A local outdoor instant reading is too old to be treated as current beyond 3h.
MAX_INSTANT_AGE_MINUTES = 180


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.suppressed = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "svg", "noscript", "template"}:
            self.suppressed += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "svg", "noscript", "template"}:
            self.suppressed = max(0, self.suppressed - 1)

    def handle_data(self, data):
        if not self.suppressed:
            part = " ".join(data.split())
            if part:
                self.parts.append(part)


def _empty(state, when=None):
    return {
        "station": STATION_LABEL, "station_uuid": STATION_UUID,
        "source": "Estações RS (republicação WeatherLink)",
        "url": PUBLIC_URL, "state": state,
        "observed_local": when.isoformat() if when is not None else None,
        "observed_utc": when.tz_convert("UTC").isoformat() if when is not None else None,
        "age_minutes": None, "rain_today_mm": None,
        "rain_month_mm": None, "rain_year_mm": None,
        "temperature_c": None, "relative_humidity_pct": None,
    }


def _now(now):
    stamp = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def _value(raw, maximum=1000, minimum=0):
    try:
        if not isinstance(raw, str):
            return None
        val = float(raw.strip().replace(",", "."))
        return val if math.isfinite(val) and minimum <= val <= maximum else None
    except (TypeError, ValueError):
        return None


def _observation_time(day, month, hour, minute, now):
    local_now = now.tz_convert(TZ)
    try:
        stamp = pd.Timestamp(
            year=local_now.year, month=int(month), day=int(day),
            hour=int(hour), minute=int(minute), tz=TZ,
        )
        # Around New Year, 31/12 belongs to the prior calendar year.
        if stamp - local_now > pd.Timedelta(days=1):
            stamp = stamp.replace(year=stamp.year - 1)
        return stamp
    except (TypeError, ValueError, OverflowError):
        return None


def parse_page(html, now=None):
    """Parse a known station block in the rendered public HTML response."""
    now = _now(now)
    if not isinstance(html, str) or not html.strip():
        return _empty("Página pública sem conteúdo")
    parser = _VisibleText()
    try:
        parser.feed(html)
    except (ValueError, TypeError):
        return _empty("HTML público inválido")
    plain = " ".join(parser.parts)
    # Site listings contain many stations. Locate the exact UUID and verify
    # that the nearest named block is Ajuricaba SIMAGRORS064 / WeatherLink.
    matches = list(re.finditer(re.escape(STATION_UUID), plain, re.I))
    for found in matches:
        p = found.start()
        vicinity = plain[max(0, p - 1100):p]
        candidates = list(re.finditer(r"Ajuricaba\s*/\s*RS\b", vicinity, re.I))
        if not candidates:
            continue
        block = vicinity[candidates[-1].start():] + plain[p:found.end()]
        # Prevent accidentally taking any preceding station's measurement.
        if len(block) > 850:
            continue
        if not re.search(r"SIMAGRORS064\s*-\s*FETAG\s*-\s*LINHA\s*26", block, re.I):
            continue
        stamp_match = re.search(
            r"\bWeather\s*link\s*\|\s*(\d{1,2})/(\d{1,2})\s*[àa]s\s*(\d{1,2}):(\d{2})",
            block, re.I,
        )
        if not stamp_match:
            continue
        stamp = _observation_time(*stamp_match.groups(), now=now)
        if stamp is None:
            continue
        age = (now - stamp.tz_convert("UTC")).total_seconds() / 60
        if age < -MAX_FUTURE_MINUTES:
            return _empty("Data futura: leitura rejeitada", when=stamp)
        result = _empty("Leitura publicada", when=stamp)
        result["age_minutes"] = round(age, 1)
        if stamp.date() != now.tz_convert(TZ).date():
            result["state"] = "Sem leitura de hoje"
            return result
        match_rain = re.search(r"\bChuva\s*🌧️?\s*(\d+(?:[.,]\d+)?)\s*mm/dia\b", block, re.I)
        rain = _value(match_rain.group(1), maximum=1000) if match_rain else None
        result["rain_today_mm"] = round(rain, 2) if rain is not None else None
        # These are accumulated counters from the SAME station and timestamp.
        # They are used only for cross-midnight reconciliation, not rain forecasts.
        if match_rain:
            tail = block[match_rain.end():]
            counters = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*mm/m[eê]s\s*\|\s*(\d+(?:[.,]\d+)?)\s*mm/ano\b", tail, re.I)
            if counters:
                month = _value(counters.group(1), maximum=5000)
                year = _value(counters.group(2), maximum=20000)
                if rain is not None and month is not None and year is not None and rain <= month <= year:
                    result["rain_month_mm"] = round(month, 2)
                    result["rain_year_mm"] = round(year, 2)
        # Only the first temperature directly after the validated station name
        # is current outside temperature; remaining temperatures are min/max.
        after_label = re.split(r"SIMAGRORS064\s*-\s*FETAG\s*-\s*LINHA\s*26", block, maxsplit=1, flags=re.I)[-1]
        mt = re.search(r"(-?\d+(?:[.,]\d+)?)\s*°\s*C", after_label[:100], re.I)
        temperature = _value(mt.group(1), minimum=-40, maximum=60) if mt else None
        mh = re.search(r"\bUmidade\b.{0,15}?\b(\d{1,3})\s*%", block, re.I)
        humidity = _value(mh.group(1), maximum=100) if mh else None
        if age <= MAX_INSTANT_AGE_MINUTES:
            result["temperature_c"] = round(temperature, 1) if temperature is not None else None
            result["relative_humidity_pct"] = int(humidity) if humidity is not None else None
        result["state"] = ("Leitura de hoje" if age <= MAX_INSTANT_AGE_MINUTES else
                           "Leitura de hoje atrasada")
        return result
    return _empty("Estação Linha 26 não identificada na página pública")


def fetch_public(now=None, session=None):
    """At most one GET; Streamlit caller caches this for 10 minutes."""
    try:
        client = session if session is not None else requests
        response = client.get(
            PUBLIC_URL, timeout=(5, 12),
            headers={"User-Agent": "AjuricabaWeatherPRO/1.0 public weather display",
                     "Accept": "text/html"},
        )
        response.raise_for_status()
        return parse_page(response.text, now=now)
    except (requests.RequestException, ValueError, TypeError):
        return _empty("Consulta pública indisponível")
