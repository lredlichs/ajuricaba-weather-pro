"""Refresh the current operational forecast; no historical collection."""
import json
from pathlib import Path
import pandas as pd
from engine import VARIABLES
from forecast_site import LOCATION, current_site
from operational import collect_operational_models, forecast, POLICY_VERSION, specialist_usage
from ensemble_rain import fetch_ensemble
from wrf_rain import collect_hourly, hourly_rain
from weather_gate import last_success
from weather_health import forecast_checks, publication_complete, can_preserve, age_hours, MAX_FORECAST_AGE_H
from source_provenance import collect_metadata, remember_last_report

DATA = Path("data")


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def frame_payload(df):
    out = df.reset_index()
    out["time"] = out["time"].map(lambda t: t.isoformat())
    return json.loads(out.to_json(orient="records", double_precision=8))


def main():
    now = pd.Timestamp.now(tz="UTC")
    diagnostics = {"attempted_utc": now.isoformat(), "location": LOCATION, "mode": "forecast"}
    forecasts, errors = collect_operational_models()
    diagnostics["forecast_errors"] = errors
    diagnostics["forecast_counts"] = {m: {v: int(df[v].notna().sum()) for v in VARIABLES if v in df} for m,df in forecasts.items()}
    previous = read_json(DATA/"latest.json")
    # Never carry an ensemble, metadata or WRF accumulations across sites.
    if not current_site(previous):
        previous = {}
    if forecasts:
        wrf = collect_hourly(previous.get("wrf", {}), attempts=diagnostics.setdefault("wrf_attempts", []))
        # Recompute time after collection; never present elapsed valid times as future forecasts.
        issued = pd.Timestamp.now(tz="UTC")
        out, matrix = forecast(forecasts, now=issued)
        wrf_rain = hourly_rain(wrf, issued).loc[issued.ceil("h"):]
        if "precipitation" in matrix and not wrf_rain.empty:
            matrix["precipitation"] = matrix["precipitation"].join(wrf_rain, how="outer")
            matrix["precipitation"].index.name = "time"
        diagnostics["wrf"] = {"run_utc": wrf.get("run_utc"), "future_hours": len(wrf_rain)}
        payload = {"generated_utc": issued.isoformat(), "station":LOCATION["station"], "location":LOCATION, "models":list(forecasts),
                   "policy_version":POLICY_VERSION, "specialist_usage":specialist_usage(out), "wrf":wrf,
                   "forecast":{v:frame_payload(df) for v,df in out.items()},
                   "comparison":{v:frame_payload(df) for v,df in matrix.items()}}
        if any(df["consensus"].notna().any() for df in out.values()):
            ens = fetch_ensemble()
            provenance = collect_metadata(forecasts)
            for model, record in provenance.items():
                remember_last_report(record, previous.get("forecast_source", {}).get(model), issued)
                record.setdefault("exact_forecast_run_verified", False)
                record["collected_utc"] = forecasts[model].attrs.get("collected_utc")
            payload["forecast_source"] = provenance
            diagnostics["forecast_source"] = provenance
            payload["ensemble"] = ens
            diagnostics["ensemble"] = {k:v for k,v in ens.items() if k != "windows"}
            diagnostics["ensemble"]["complete_windows"] = len(ens.get("windows", {}))
            checks = forecast_checks(payload, issued)
            diagnostics["source_checks"] = checks
            if publication_complete(checks) and not errors:
                diagnostics["forecast_state"] = "Dados coletados"
            else:
                diagnostics["forecast_state"] = "Coleta parcial dos modelos"
            # Never replace a complete current set of four forecasts with
            # a degraded attempt; preserve its original collection timestamp.
            if diagnostics["forecast_state"] != "Dados coletados" and can_preserve(previous, issued):
                diagnostics["forecast_state"] = "Coleta parcial; último arquivo completo preservado"
            else:
                # Independently preserve a still-valid ensemble if this attempt failed.
                # The attempt diagnostics continue to show the actual failure.
                if checks["ensemble"]["state"] != "ok":
                    old_ens = previous.get("ensemble", {})
                    old_age = age_hours(old_ens.get("generated_utc"), issued)
                    if old_age is not None and old_age <= MAX_FORECAST_AGE_H and old_ens.get("members") == 51:
                        old_coverage = forecast_checks({**payload, "ensemble": old_ens}, issued)["ensemble"]
                        if old_coverage["coverage"]["days"]["valid"] > checks["ensemble"]["coverage"]["days"]["valid"]:
                            payload["ensemble"] = old_ens
                write_json(DATA/"latest.json", payload)
            diagnostics["published_utc"] = read_json(DATA/"latest.json").get("generated_utc")
        else:
            diagnostics["forecast_state"] = "Sem previsões futuras válidas"
    else:
        diagnostics["forecast_state"] = "Todas as fontes falharam; último arquivo preservado"
    diagnostics.setdefault("source_checks", forecast_checks({}, now))
    diagnostics.setdefault("published_utc", previous.get("generated_utc"))
    diagnostics["last_success_utc"] = (last_success(diagnostics)
                                       or last_success(read_json(DATA/"diagnostics.json")))
    write_json(DATA/"diagnostics.json", diagnostics)
    print(json.dumps(diagnostics, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
