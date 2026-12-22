"""Fail the GitHub job when collection data is incomplete or delayed."""
from pathlib import Path
import os
import sys
import pandas as pd
from collect import read_json
from weather_health import age_hours, collection_issues, MAX_STATION_AGE_H
from forecast_coverage import model_checks, MODELS

DATA = Path("data")


def main():
    now = pd.Timestamp.now(tz="UTC")
    ledger = read_json(DATA/"rain_accuracy.json")
    if "--station-only" in sys.argv:
        health = ledger.get("station_health", {})
        age = age_hours(ledger.get("updated_utc"), now)
        ok = health.get("state") == "ok" and health.get("accepted") is True
        issues = [] if ok and age is not None and age <= MAX_STATION_AGE_H else ["L26: coleta ausente ou inválida"]
    else:
        issues = collection_issues(read_json(DATA/"diagnostics.json"), ledger,
                                   read_json(DATA/"sky_diagnostics.json"), now)
        current = model_checks(read_json(DATA/"latest.json"), now.to_pydatetime())
        for model in MODELS:
            if current[model]["state"] != "ok":
                issues.append(f"{model}: arquivo publicado incompleto ou inválido")
    summary = "## Monitoramento meteorológico\n" + (
        "\n".join("- ⚠️ "+x for x in issues) if issues else "Todas as fontes verificadas na última coleta.")
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
            f.write(summary+"\n")
    if issues:
        for issue in issues:
            print("::error::"+issue)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
