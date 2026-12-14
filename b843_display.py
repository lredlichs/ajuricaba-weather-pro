"""Centralized, rate-limit-aware B843 collector for the display only."""
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import pandas as pd
import requests
from station_live import fetch_recent, fetch_sertao, summarize
from collect import read_json, write_json

OUT = Path("data/b843_display.json")
H = pd.Timedelta(hours=1)

def timestamp(value):
    try:
        t = pd.Timestamp(value)
        return t.tz_convert("UTC") if pd.notna(t) and t.tzinfo else None
    except (TypeError, ValueError):
        return None

def retry_until(response, now, minimum):
    raw = response.headers.get("Retry-After", "") if response is not None else ""
    result = now + minimum
    try:
        if raw.isdecimal():
            result = max(result, now + pd.Timedelta(seconds=int(raw)))
        elif raw:
            result = max(result, pd.Timestamp(parsedate_to_datetime(raw)).tz_convert("UTC"))
    except (ValueError, OverflowError, TypeError):
        pass
    return result

def collect():
    now = pd.Timestamp.now(tz="UTC")
    saved = read_json(OUT)
    if saved.get("station") != "B843":
        saved = {"station": "B843"}
    issues = []
    old_time = timestamp(saved.get("last_observed_utc"))
    next_mirror = timestamp(saved.get("mirror_not_before_utc"))
    count = int(saved.get("mirror_429_count", 0))
    result = None
    source = None
    try:
        obs, status = fetch_recent(now)
        if not obs.empty and now - obs.index.max() <= 3 * H:
            result, source = summarize(obs, now), "API oficial INMET"
        else:
            issues.append("INMET: " + str(status) + " (sem leitura recente)")
    except Exception as exc:
        issues.append("INMET: " + str(exc)[:200])
    if result is None:
        if next_mirror is not None and now < next_mirror:
            issues.append("Agência Sertão: pausa por limite de acesso; próxima consulta permitida após " + next_mirror.isoformat())
        else:
            try:
                obs = fetch_sertao(now)
                if not obs.empty and now - obs.index.max() <= 3 * H:
                    result, source = summarize(obs, now), "Agência Sertão · dados INMET"
                    count, next_mirror = 0, None
                else:
                    issues.append("Agência Sertão: sem observações recentes")
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status == 429:
                    count += 1
                    minimum = pd.Timedelta(hours=min(168, 24 * 2 ** min(count - 1, 3)))
                    next_mirror = retry_until(exc.response, now, minimum)
                    issues.append("Agência Sertão: HTTP 429; consultas suspensas até " + next_mirror.isoformat())
                elif status in (401, 403):
                    next_mirror = retry_until(exc.response, now, pd.Timedelta(days=7))
                    issues.append("Agência Sertão: acesso não autorizado; pausa até " + next_mirror.isoformat())
                else:
                    issues.append("Agência Sertão: " + str(exc)[:200])
            except Exception as exc:
                issues.append("Agência Sertão: " + str(exc)[:200])
    if result is not None:
        new_time = timestamp(result.get("last_observed_utc"))
        if new_time is not None and (old_time is None or new_time >= old_time):
            saved.update(result, source=source)
    saved.update(checked_utc=now.isoformat(), live_issues=issues,
                 mirror_not_before_utc=next_mirror.isoformat() if next_mirror is not None else None,
                 mirror_429_count=count)
    write_json(OUT, saved)
    print("B843:", saved.get("last_observed_utc"), saved.get("source"), issues)

if __name__ == "__main__":
    collect()
