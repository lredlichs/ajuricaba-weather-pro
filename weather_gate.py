"""Use local three-hour windows, including for delayed GitHub Actions runs."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from forecast_coverage import MODELS, model_checks

LOCAL = ZoneInfo("America/Sao_Paulo")
SCHEDULE = "0,30 * * * *"


def window(now, minutes):
    local = now.astimezone(LOCAL)
    slot = (local.hour * 60 + local.minute) // minutes
    return local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=slot * minutes)


def next_slot(now, minutes=30):
    upcoming = window(now, minutes) + timedelta(minutes=minutes)
    if minutes == 180:
        extra = window(now, 1440) + timedelta(hours=20, minutes=30)
        if now < extra < upcoming:
            return extra
    return upcoming


def confirmed(report):
    checks = report.get("source_checks")
    return (report.get("forecast_state") == "Dados coletados"
            and not report.get("forecast_errors") and isinstance(checks, dict)
            and all(isinstance(checks.get(m), dict) and checks[m].get("state") == "ok"
                    for m in MODELS))


def last_success(report):
    if confirmed(report) and report.get("published_utc"):
        return report["published_utc"]
    return report.get("last_success_utc")


def station_success(ledger):
    health = ledger.get("station_health", {})
    if health.get("state") == "ok" and health.get("accepted") is True:
        return ledger.get("updated_utc")
    return ledger.get("last_success_utc")


def clock_labels(stamp, now, minutes):
    local = now.astimezone(LOCAL)
    previous = "—"
    try:
        stamp = datetime.fromisoformat(stamp)
        if stamp.tzinfo is not None and stamp <= local:
            stamp = stamp.astimezone(LOCAL)
            previous = stamp.strftime("%H:%M" if stamp.date() == local.date() else "%d/%m %H:%M")
    except (TypeError, ValueError, OverflowError):
        pass
    return previous, next_slot(local, minutes).strftime("%H:%M")


def should_collect(event, schedule, now, latest, diagnostics):
    # The L26 collector runs on every invocation. Only the model jobs use this gate.
    if event != "schedule":
        return True
    try:
        published = datetime.fromisoformat(latest["generated_utc"])
        start = window(now, 180)
        extra = window(now, 1440) + timedelta(hours=20, minutes=30)
        if start < extra <= now:
            start = extra
        if not start <= published <= now:
            return True
        if not confirmed(diagnostics) or diagnostics["published_utc"] != latest["generated_utc"]:
            return True
        current = model_checks(latest, now)
        return any(current[m]["state"] != "ok" for m in MODELS)
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
        return True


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
    print("Schedule:", event.get("schedule"), "UTC:", now.isoformat(), "collect:", run)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("forecast=" + str(run).lower(), file=output)
