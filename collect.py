"""Collect forecasts, station observations and reproducible calibration reports."""
from __future__ import annotations
import argparse
import io
import json
import os
import time
from pathlib import Path
import unicodedata
import zipfile
import numpy as np
import pandas as pd
import requests
from engine import (MODELS, VARIABLES, LEADS, LAT, LON, ELEV, collect_models, fetch_model,
                    calibrate, fetch_inmet, quality_control, parse_inmet)
from operational import collect_operational_models, forecast, POLICY_VERSION, specialist_usage

DATA = Path("data")
START = pd.Timestamp("2025-12-01", tz="UTC")


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c)).upper()


def read_station_csv(raw):
    """INMET annual station CSV: metadata checked; hours and precipitation are UTC."""
    content = raw.decode("latin-1") if isinstance(raw, bytes) else raw
    rows = content.splitlines()
    header = next((i for i, row in enumerate(rows[:15]) if plain(row).startswith("DATA;")), None)
    if header is None or not any("B843" in row.upper() for row in rows[:header]):
        raise ValueError("CSV não identificado como estação B843.")
    df = pd.read_csv(io.StringIO("\n".join(rows[header:])), sep=";", decimal=",", na_values=["-9999", "-9999,0", "-9999.0", "null"])
    normalized = {plain(c): c for c in df.columns}
    def col(prefix):
        return next((c for n, c in normalized.items() if n.startswith(prefix)), None)
    date, hour = col("DATA"), col("HORA")
    if not date or not hour:
        raise ValueError("CSV sem data/hora.")
    h = df[hour].astype(str).str.replace(r"\D", "", regex=True).str.zfill(4)
    dates = pd.to_datetime(df[date], errors="coerce", format="mixed")
    ts = pd.to_datetime(dates.dt.strftime("%Y-%m-%d")+" "+h.str[:2]+":"+h.str[2:], utc=True, errors="coerce")
    out = pd.DataFrame(index=pd.DatetimeIndex(ts, name="time"))
    mapping = {
        "temperature_2m": "TEMPERATURA DO AR - BULBO SECO",
        "precipitation": "PRECIPITACAO TOTAL",
        "relative_humidity_2m": "UMIDADE RELATIVA DO AR, HORARIA",
        "wind_speed_10m": "VENTO, VELOCIDADE HORARIA",
        "wind_gusts_10m": "VENTO, RAJADA MAXIMA",
    }
    for v, prefix in mapping.items():
        key = col(prefix)
        if key:
            num = pd.to_numeric(df[key].astype(str).str.replace(",", ".", regex=False), errors="coerce").to_numpy()
            out[v] = num * (3.6 if v.startswith("wind_") else 1)
    return quality_control(out.loc[~out.index.isna()])


def download_annual(year):
    url = f"https://portal.inmet.gov.br/uploads/dadoshistoricos/{year}.zip"
    with requests.get(url, timeout=(12, 90), stream=True) as response:
        response.raise_for_status()
        buffer = io.BytesIO()
        for block in response.iter_content(1024*1024):
            buffer.write(block)
            if buffer.tell() > 250*1024*1024:
                raise ValueError("Arquivo anual maior que 250 MB; download interrompido.")
    with zipfile.ZipFile(buffer) as archive:
        names = [n for n in archive.namelist() if "_B843_" in n.upper() and n.lower().endswith(".csv")]
        if not names:
            raise ValueError(f"B843 não consta no arquivo oficial de {year}.")
        return quality_control(pd.concat([read_station_csv(archive.read(n)) for n in sorted(names)]))


def station_history(start, end, local_csv=None):
    issues = []
    if local_csv:
        return read_station_csv(Path(local_csv).read_bytes()).loc[start:end], issues, ["CSV B843 fornecido pelo usuário"]
    obs, api_issues = fetch_inmet(str(start.date()), str(end.date()))
    issues.extend(api_issues)
    obs = obs.dropna(how="all")
    frames, sources = ([obs], ["API INMET B843"]) if not obs.empty else ([], [])
    expected = max(1, int((end-start).total_seconds()/3600))
    if len(obs) < .75*expected:
        for year in range(start.year, end.year+1):
            try:
                annual = download_annual(year).dropna(how="all")
                if not annual.empty:
                    frames.append(annual)
                    sources.append(f"INMET ZIP {year}")
            except Exception as e:
                issues.append(f"INMET ZIP {year}: {e}")
    if not frames:
        return parse_inmet([]), issues, sources
    # Preserve observations already available from API; fill their gaps with annual CSV.
    merged = frames[0]
    for f in frames[1:]:
        merged = merged.combine_first(f)
    return quality_control(merged).loc[start:end].dropna(how="all"), issues, sources


def frame_payload(df):
    out = df.reset_index()
    out["time"] = out["time"].map(lambda t: t.isoformat())
    return json.loads(out.to_json(orient="records", double_precision=8))


def run_calibration(now, local_csv=None):
    end = now.floor("D")-pd.Timedelta(hours=1)
    obs, station_issues, sources = station_history(START, end, local_csv)
    diag = {"station": "B843", "sources": sources, "issues": station_issues,
            "rows": int(len(obs)), "coverage": {v: int(obs[v].notna().sum()) for v in VARIABLES}}
    if obs.empty:
        diag["state"] = "Sem observações locais; nenhum treinamento efetuado."
        return diag
    diag.update(first=obs.index.min().isoformat(), last=obs.index.max().isoformat())
    if obs.index.max()-obs.index.min() < pd.Timedelta(days=90):
        diag["state"] = "Menos de 90 dias; nenhum treinamento efetuado."
        return diag
    begin, last = obs.index.min().floor("D"), obs.index.max().floor("D")
    parts = {m: [] for m in MODELS}
    archive_issues = []
    # Small batches avoid oversized queries; use exact lead times, never reanalysis as truth.
    cur = begin
    while cur <= last:
        stop = min(cur + pd.Timedelta(days=29), last)
        start_s, end_s = str(cur.date()), str(stop.date())
        data, errors = collect_models(start_s, end_s)
        first_errors = dict(errors)
        recovered = []
        # Retry only failed models with a transient transport/server error.
        # Serial retries avoid increasing simultaneous pressure on the free endpoint.
        for model in MODELS:
            if model in data:
                continue
            error = str(errors.get(model, "")).lower()
            if not any(k in error for k in ("timeout", "timed out", "connection", "502", "503", "504")):
                continue
            time.sleep(2)
            try:
                df, warnings = fetch_model(model, start_s, end_s)
                if not df.dropna(how="all").empty:
                    data[model] = df
                    recovered.append(model)
                    if warnings:
                        errors[model] = "; ".join(warnings)
                    else:
                        errors.pop(model, None)
            except Exception as e:
                errors[model] = str(e)
        for m, df in data.items():
            parts[m].append(df)
        archive_issues.append({"start": start_s, "end": end_s, "errors": errors,
                               "initial_errors": first_errors, "recovered": recovered,
                               "available": list(data)})
        if not data and len(archive_issues) >= 2 and not any(parts.values()):
            break
        cur = stop + pd.Timedelta(days=1)
    archive = {m: pd.concat(p).sort_index().loc[lambda x: ~x.index.duplicated(keep="last")] for m,p in parts.items() if p}
    diag["archive_batches"] = archive_issues
    diag["archive_counts"] = {m: {col: int(df[col].notna().sum()) for col in df} for m, df in archive.items()}
    result = calibrate(archive, obs)
    result["observation_sources"] = sources
    result["observation_coverage"] = diag["coverage"]
    diag["groups"] = len(result["groups"])
    diag["calibration_issues"] = result["issues"]
    diag["state"] = "Calibração retrospectiva disponível" if result["groups"] else "Sem amostra comum suficiente"
    # Keep a dated previous result when an external service fails.
    if result["groups"]:
        write_json(DATA/"calibration.json", result)
    return diag


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--station-csv", help="Legado INMET desativado (não utilizado)")
    args = parser.parse_args()
    now = pd.Timestamp.now(tz="UTC")
    diagnostics = {"attempted_utc": now.isoformat(), "location": {"station":"SIMAGRORS064-FETAG-LINHA 26","lat":LAT,"lon":LON,"elevation":ELEV}, "mode": "forecast"}
    # Historical B843 calibration is discontinued. Forecasts stay independent.
    diagnostics["history"] = {"state": "Calibração INMET desativada; "
                                            "aguardando histórico completo Linha 26"}
    if args.calibrate:
        diagnostics["history"]["note"] = ("--calibrate obsoleto: não consulta B843 nem "
                                             "modifica a calibração existente")
    calibration = read_json(DATA/"calibration.json")
    if calibration:
        diagnostics["calibration_generated_utc"] = calibration.get("generated_utc")
    forecasts, errors = collect_operational_models()
    diagnostics["forecast_errors"] = errors
    diagnostics["forecast_counts"] = {m: {v: int(df[v].notna().sum()) for v in VARIABLES if v in df} for m,df in forecasts.items()}
    if forecasts:
        # Recompute time after collection; never present elapsed valid times as future forecasts.
        issued = pd.Timestamp.now(tz="UTC")
        out, matrix = forecast(forecasts, calibration, issued)
        payload = {"generated_utc": issued.isoformat(), "station":"SIMAGRORS064-FETAG-LINHA 26", "models":list(forecasts),
                   "calibration_generated_utc":calibration.get("generated_utc"),
                   "policy_version":POLICY_VERSION, "specialist_usage":specialist_usage(out),
                   "forecast":{v:frame_payload(df) for v,df in out.items()},
                   "comparison":{v:frame_payload(df) for v,df in matrix.items()}}
        if any(df["consensus"].notna().any() for df in out.values()):
            write_json(DATA/"latest.json", payload)
            diagnostics["forecast_state"] = "Dados coletados"
        else:
            diagnostics["forecast_state"] = "Sem previsões futuras válidas"
    else:
        diagnostics["forecast_state"] = "Todas as fontes falharam; último arquivo preservado"
    write_json(DATA/"diagnostics.json", diagnostics)
    print(json.dumps(diagnostics, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
