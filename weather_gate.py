"""Decide after concurrency lock and checkout, using the last published forecast."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from weather_health import GLOBAL_MODELS, forecast_checks

MODELS = (*GLOBAL_MODELS, "cptec_wrf")

EXTRA = "8,38,53 * * * *"


def should_collect(event, schedule, now, latest, diagnostics):
    recovery = event == "schedule" and schedule == EXTRA
    regular = event == "schedule" and schedule == "23 * * * *"
    # Never suppress manual requests, deployments or the two L26 rollover jobs.
    if not (recovery or regular):
        return True
    try:
        published = datetime.fromisoformat(latest["generated_utc"].replace("Z", "+00:00"))
        age = (now - published).total_seconds()
    except (ValueError, KeyError, AttributeError, TypeError, OverflowError):
        return True
    if age < 0 or age >= (75 if recovery else 30) * 60:
        return True
    # Check the live seven-day window, including the new day after midnight.
    # Ensemble and cloud cover are monitored separately.
    try:
        current = forecast_checks({"comparison": latest["comparison"]}, now)
        attempted = diagnostics["source_checks"]
        failed = [m for m in MODELS if current[m]["state"] != "ok"
                  or attempted[m]["state"] != "ok" or m in diagnostics.get("forecast_errors", {})]
        if diagnostics["published_utc"] != latest["generated_utc"]:
            print("Forecast and diagnostics are out of sync")
            return True
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
        print("Invalid forecast or diagnostics")
        return True
    if failed:
        print("Incomplete forecast or failed request:", ", ".join(failed))
    return bool(failed)


def read_snapshot(name):
    try:
        return json.loads(Path(name).read_text())
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    latest = read_snapshot("data/latest.json")
    diagnostics = read_snapshot("data/diagnostics.json")
    now = datetime.now(timezone.utc)
    run = should_collect(os.environ["GITHUB_EVENT_NAME"], event.get("schedule"),
                         now, latest, diagnostics)
    print("UTC:", now.isoformat(), "collect:", run)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("run=" + str(run).lower(), file=output)
