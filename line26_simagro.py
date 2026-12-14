"""Daily rainfall from the official SIMAGRO-RS portal, not instantaneous weather.
Keep the source's original day labels and sample counts; never certify local
24-hour coverage for the forecast ranking until the day basis is established.
"""
import json
import math
import os
import ssl
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

OUT = Path("data/line26_simagro_rain.json")
STATION = "001D0A71875F"
CODE = "SIMAGRORS064"
BASE = f"https://simagro.rs.gov.br/api/dados/diario/simagro_rs_davis/{STATION}/"
TZ = ZoneInfo("America/Sao_Paulo")
EXPECTED = 96  # Observed common count; not independently certified.
START = date(2026, 11, 14)


def normalize(payload, first, last, today):
    if not isinstance(payload, list) or not payload:
        raise ValueError("Resposta sem lista de observações")
    rows = {}
    for raw in payload:
        if not isinstance(raw, dict) or raw.get("stid") != STATION:
            raise ValueError("Identificador da estação ausente ou diferente")
        stamp = raw.get("Data")
        if not isinstance(stamp, str):
            raise ValueError("Data ausente")
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        day = parsed.date()
        if (parsed.hour, parsed.minute, parsed.second, parsed.microsecond) != (0, 0, 0, 0):
            raise ValueError("Data diária fora do padrão")
        if not first <= day <= last or day > today:
            raise ValueError("Data fora do período solicitado")
        mm = raw.get("prec_accum")
        count = raw.get("prec_data_count")
        if (type(mm) not in (int, float) or not math.isfinite(mm) or not 0 <= mm <= 1000
                or type(count) is not int or not 1 <= count <= 1000):
            continue
        key = day.isoformat()
        row = {"date": key, "source_timestamp_utc": stamp, "mm": float(mm),
               "prec_data_count": count, "expected_samples": EXPECTED,
               "partial": day == today or count != EXPECTED, "verified_24h": False}
        if key in rows and rows[key] != row:
            raise ValueError("Registros conflitantes para a mesma data")
        rows[key] = row
    if not rows:
        raise ValueError("Nenhuma medição válida")
    return rows


def merge(saved, rows):
    old = {r["date"]: r for r in saved.get("days", [])}
    for key, row in rows.items():
        prior = old.get(key, {})
        # Do not replace a stronger record with a degraded response.
        if prior.get("prec_data_count", 0) > row["prec_data_count"]:
            continue
        old[key] = row
    saved["days"] = [old[k] for k in sorted(old)]
    return saved


def retry_at(response, now):
    until = now + timedelta(hours=24)
    raw = response.headers.get("Retry-After", "")
    try:
        proposed = (now + timedelta(seconds=int(raw)) if raw.isdecimal()
                    else parsedate_to_datetime(raw))
        if proposed.tzinfo is not None:
            until = max(until, proposed)
    except (ValueError, TypeError, OverflowError):
        pass
    return until.isoformat()


def save(path, doc):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def collect(path=OUT, now=None, session=None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(TZ).date()
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("station_code") != CODE or doc.get("station_id") != STATION:
        raise ValueError("Arquivo histórico com identificação incorreta")
    if doc.get("access_blocked"):
        print("SIMAGRO: acesso suspenso até revisão da autorização")
        return doc
    pause = doc.get("retry_not_before_utc")
    if pause and now < datetime.fromisoformat(pause):
        print("SIMAGRO: aguardando prazo de Retry-After")
        return doc
    latest = max((date.fromisoformat(r["date"]) for r in doc["days"]), default=START)
    first = max(START, today - timedelta(days=30), min(today - timedelta(days=6), latest - timedelta(days=2)))
    url = f"{BASE}{first:%Y%m%d}/{today:%Y%m%d}/"
    http = session or requests
    doc["last_checked_utc"] = now.isoformat()
    try:
        # Use the runner trust store (which may contain additional trusted CA
        # certificates). TLS verification remains mandatory.
        system_ca = ssl.get_default_verify_paths().cafile
        verify = system_ca if system_ca and Path(system_ca).is_file() else True
        res = http.get(url, timeout=(8, 30), verify=verify, headers={
            "Accept": "application/json",
            "User-Agent": "AjuricabaWeatherPRO/1.0 (daily rainfall history)",
        }, allow_redirects=False)
        if res.status_code == 429:
            doc["retry_not_before_utc"] = retry_at(res, now)
            doc["collection_status"] = "HTTP 429 · coleta pausada"
        elif res.status_code in (401, 403):
            doc["access_blocked"] = True
            doc["collection_status"] = f"HTTP {res.status_code} · coleta suspensa até autorização"
        elif res.status_code != 200:
            doc["collection_status"] = f"HTTP {res.status_code} · arquivo preservado"
        else:
            rows = normalize(res.json(), first, today, today)
            merge(doc, rows)
            doc["source"] = "SIMAGRO-RS · API oficial do portal e histórico importado"
            doc["last_success_utc"] = now.isoformat()
            doc["retry_not_before_utc"] = None
            doc["collection_status"] = "Consulta API concluída"
    except requests.exceptions.SSLError as exc:
        # This endpoint has no credentials in its URL; log only TLS diagnostics.
        print("SIMAGRO TLS:", str(exc)[:700])
        doc["collection_status"] = "Falha SSL na validação do certificado · arquivo preservado"
    except (requests.RequestException, ValueError, TypeError, OverflowError) as exc:
        doc["collection_status"] = f"Consulta indisponível ({type(exc).__name__}) · arquivo preservado"
    save(path, doc)
    print("SIMAGRO:", doc["collection_status"], "|", len(doc["days"]), "datas")
    return doc


if __name__ == "__main__":
    collect()
