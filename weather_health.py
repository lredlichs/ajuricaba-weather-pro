"""Independent health checks for forecast snapshots and collector attempts.

All dates are in UTC internally. Checks never invent missing rain or mutate the
historical verification ledger. A green workflow means the checks passed, not
that a numerical forecast is guaranteed to be correct.
"""
from __future__ import annotations

from datetime import timedelta
import math
import pandas as pd
from forecast_coverage import GLOBAL_MODELS, MODELS, FIELDS, model_checks, valid_number

TZ = "America/Sao_Paulo"
HOUR = pd.Timedelta(hours=1)
LABELS = dict(zip(GLOBAL_MODELS, ("ICON", "GFS", "ECMWF")))
MAX_STATION_AGE_H = 1
MAX_COLLECTION_AGE_H = 3
MAX_FORECAST_AGE_H = 12


def age_hours(stamp, now):
    try:
        t = pd.Timestamp(stamp)
        n = pd.Timestamp(now)
        if pd.isna(t) or t.tzinfo is None or n.tzinfo is None:
            return None
        age = (n - t).total_seconds() / 3600
        return age if math.isfinite(age) and age >= -1/30 else None
    except (TypeError, ValueError, OverflowError):
        return None


def periods(now):
    """Exact UI horizon, including end-of-hour timestamps for rainfall."""
    now = pd.Timestamp(now).tz_convert("UTC")
    first = now.ceil("h")
    end = (now.tz_convert(TZ).normalize() + pd.DateOffset(days=7)).tz_convert("UTC")
    return first, end


def forecast_checks(payload, now):
    start, end = periods(now)
    statuses = model_checks(payload, pd.Timestamp(now).to_pydatetime())
    ens = payload.get("ensemble", {})
    today = pd.Timestamp(now).tz_convert(TZ).normalize()
    window_starts = list(dict.fromkeys(max(start, (today + pd.DateOffset(days=i)).tz_convert("UTC"))
                                      for i in range(7)))
    window_starts = [t for t in window_starts if t < end]
    valid_windows = 0
    for t in window_starts:
        window = ens.get("windows", {}).get(t.isoformat(), {})
        counts = [window.get("above", {}).get(str(x)) for x in (1,10,25,50)]
        if window.get("members") == 51 and all(type(x) is int and 0 <= x <= 51 for x in counts) and counts == sorted(counts, reverse=True):
            valid_windows += 1
    ens_age = age_hours(ens.get("generated_utc"), now)
    if ens_age is None or ens_age > MAX_FORECAST_AGE_H or ens.get("members") != 51:
        valid_windows = 0
    statuses["ensemble"] = {"state": "ok" if valid_windows == len(window_starts) and valid_windows else
                            "partial" if valid_windows else "missing",
                            "coverage": {"days": {"valid": valid_windows, "expected": len(window_starts)}}}
    return statuses


def core_complete(checks):
    return all(checks.get(m, {}).get("state") == "ok" for m in GLOBAL_MODELS)


def publication_complete(checks):
    # The Streamlit live fallback uses core_complete for its global-only data.
    return all(checks.get(m, {}).get("state") == "ok" for m in MODELS)


def can_preserve(payload, now):
    age = age_hours(payload.get("generated_utc"), now)
    return age is not None and age <= MAX_FORECAST_AGE_H and publication_complete(forecast_checks(payload, now))


def station_check(reading, now):
    age = age_hours(reading.get("observed_utc"), now)
    rain = reading.get("rain_today_mm")
    same_day = False
    if age is not None:
        same_day = pd.Timestamp(reading["observed_utc"]).tz_convert(TZ).date() == pd.Timestamp(now).tz_convert(TZ).date()
    identity = reading.get("station_uuid") == "2fd50acd-d02b-4b69-9214-0fa4de00f703"
    counters = reading.get("rain_month_mm"), reading.get("rain_year_mm")
    valid = identity and same_day and valid_number(rain, 0, 1000)
    full = valid and valid_number(counters[0],0,5000) and valid_number(counters[1],0,20000) and rain <= counters[0] <= counters[1]
    state = "ok" if full and age <= .5 else "partial" if valid else "missing"
    return {"state": state, "observed_utc": reading.get("observed_utc"), "source": reading.get("source"),
            "age_minutes": round(age*60, 1) if age is not None else None,
            "counters_valid": bool(full)}


def collection_issues(diag, ledger, sky_diag, now):
    """Check actual attempts and per-source completeness, not just exit code."""
    issues = []
    for label, stamp in (("Previsão", diag.get("attempted_utc")), ("Previsão publicada", diag.get("published_utc")), ("L26", ledger.get("updated_utc")),
                         ("Nebulosidade", sky_diag.get("generated_utc"))):
        age = age_hours(stamp, now)
        limit = MAX_STATION_AGE_H if label == "L26" else MAX_COLLECTION_AGE_H
        if age is None or age > limit:
            issues.append(f"{label}: coleta ausente ou atrasada")
    local = pd.Timestamp(now).tz_convert(TZ)
    # Include absent month-end records as well as recorded but incomplete ones.
    days = ledger.get("days", {})
    try:
        first = pd.Timestamp(ledger.get("start_date") or min(days)).date()
        if pd.isna(first):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        first = local.date() - timedelta(days=1)
    for month_end in pd.date_range(first, local.date(), freq=pd.offsets.MonthEnd()):
        due_date = month_end.date() + timedelta(days=1)
        if local.date() < due_date or (local.date() == due_date and local.hour < 1):
            continue
        closing_day = month_end.date().isoformat()
        if days.get(closing_day, {}).get("line26_complete") is not True:
            issues.append(f"L26: fechamento de {closing_day} pendente de comprovação")
    checks = diag.get("source_checks", {})
    for key in (*GLOBAL_MODELS, "cptec_wrf", "ensemble"):
        if checks.get(key, {}).get("state") != "ok":
            issues.append(f"{LABELS.get(key, {'cptec_wrf':'WRF','ensemble':'ENS'}.get(key,key))}: cobertura incompleta ou indisponível")
    for key, label in LABELS.items():
        if key in diag.get("forecast_errors", {}):
            issues.append(f"{label}: erro na consulta")
        if diag.get("forecast_source",{}).get(key,{}).get("state") == "delayed":
            issues.append(f"{label}: metadados do provedor indicam atraso")
    if diag.get("forecast_state") != "Dados coletados":
        issues.append("Previsão: última tentativa não foi integral")
    if ledger.get("station_health", {}).get("state") != "ok":
        issues.append("L26: medição atrasada, inválida ou sem acumuladores")
    # Cloud icons require consensus for every hour. Keep individual gaps visible.
    hours = sky_diag.get("expected_hours")
    consensus = (type(hours) is int and 0 < hours <= 168
                 and sky_diag.get("consensus_hours") == hours)
    if not consensus and (hours is not None or sky_diag.get("errors")
                          or set(sky_diag.get("models", [])) != set(GLOBAL_MODELS)
                          or sky_diag.get("complete_models") != 3):
        issues.append("Nebulosidade: coleta incompleta")
    return list(dict.fromkeys(issues))
