"""Refresh the current operational forecast; no historical collection."""
import json
from pathlib import Path
import pandas as pd
from engine import VARIABLES, LAT, LON, ELEV
from operational import collect_operational_models, forecast, POLICY_VERSION, specialist_usage
from ensemble_rain import fetch_ensemble
from wrf_rain import collect_hourly, hourly_rain

DATA = Path("data")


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


def frame_payload(df):
    out = df.reset_index()
    out["time"] = out["time"].map(lambda t: t.isoformat())
    return json.loads(out.to_json(orient="records", double_precision=8))


def main():
    now = pd.Timestamp.now(tz="UTC")
    diagnostics = {"attempted_utc": now.isoformat(), "location": {"station": "SIMAGRORS064-FETAG-LINHA 26", "lat": LAT, "lon": LON, "elevation": ELEV}, "mode": "forecast"}
    forecasts, errors = collect_operational_models()
    diagnostics["forecast_errors"] = errors
    diagnostics["forecast_counts"] = {m: {v: int(df[v].notna().sum()) for v in VARIABLES if v in df} for m,df in forecasts.items()}
    if forecasts:
        wrf = collect_hourly(read_json(DATA/"latest.json").get("wrf", {}))
        # Recompute time after collection; never present elapsed valid times as future forecasts.
        issued = pd.Timestamp.now(tz="UTC")
        out, matrix = forecast(forecasts, now=issued)
        wrf_rain = hourly_rain(wrf, issued).loc[issued.ceil("h"):]
        if "precipitation" in matrix and not wrf_rain.empty:
            matrix["precipitation"] = matrix["precipitation"].join(wrf_rain, how="outer")
            matrix["precipitation"].index.name = "time"
        diagnostics["wrf"] = {"run_utc": wrf.get("run_utc"), "future_hours": len(wrf_rain)}
        payload = {"generated_utc": issued.isoformat(), "station":"SIMAGRORS064-FETAG-LINHA 26", "models":list(forecasts),
                   "policy_version":POLICY_VERSION, "specialist_usage":specialist_usage(out), "wrf":wrf,
                   "forecast":{v:frame_payload(df) for v,df in out.items()},
                   "comparison":{v:frame_payload(df) for v,df in matrix.items()}}
        if any(df["consensus"].notna().any() for df in out.values()):
            ens = fetch_ensemble()
            payload["ensemble"] = ens
            diagnostics["ensemble"] = {k:v for k,v in ens.items() if k != "windows"}
            diagnostics["ensemble"]["complete_windows"] = len(ens.get("windows", {}))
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
