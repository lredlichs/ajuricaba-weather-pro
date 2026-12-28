"""Use local three-hour windows, including for delayed GitHub Actions runs."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from forecast_site import current_site
from forecast_coverage import MODELS, model_checks

LOCAL = ZoneInfo("America/Sao_Paulo")
SCHEDULE = "7,37 * * * *"


def window(now, minutes):
    local = now.astimezone(LOCAL)
    slot = (local.hour * 60 + local.minute) // minutes
    return local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=slot * minutes)


def next_slot(now, minutes=30):
    # Collections are scheduled at :07 and :37, offset from the crowded
    # :00/:30 minutes; windows still start on the half hour.
    upcoming = window(now, minutes) + timedelta(minutes=7)
    while upcoming <= now:
        upcoming += timedelta(minutes=minutes)
    if minutes == 180:
        for minute in (7, 37):
            extra = window(now, 1440) + timedelta(hours=20, minutes=minute)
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
    # Resolve by actual local slot even if GitHub delayed either trigger.
    if event not in ("schedule", "workflow_run") or not current_site(latest):
        return True
    try:
        published = datetime.fromisoformat(latest["generated_utc"])
        start = window(now, 180)
        # Two independent opportunities before the 21:00 cutoff.
        if now.astimezone(LOCAL).hour == 20:
            start = window(now, 30)
        if not start <= published <= now:
            return True
        if not confirmed(diagnostics) or diagnostics["published_utc"] != latest["generated_utc"]:
            return True
        current = model_checks(latest, now)
        return any(current[m]["state"] != "ok" for m in MODELS)
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
        return True


def station_due(ledger, now):
    """A late primary and the safety trigger share the same half-hour slot."""
    try:
        health = ledger["station_health"]
        saved = datetime.fromisoformat(ledger["updated_utc"])
        return not (health["state"] == "ok" and health["accepted"] is True
                    and window(now, 30) <= saved <= now)
    except (KeyError, TypeError, ValueError, OverflowError):
        return True


def recent_attempt(report, now):
    """Avoid retry storms when several delayed triggers land together."""
    try:
        attempted = datetime.fromisoformat(report["attempted_utc"])
        return max(window(now, 30), now - timedelta(minutes=10)) <= attempted <= now
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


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
    trigger = "workflow_run" if os.getenv("WEATHER_TIMER") else os.environ["GITHUB_EVENT_NAME"]
    run = should_collect(trigger, event.get("schedule"),
                         now, latest, diagnostics)
    if not current_site(read_snapshot("data/sky.json")):
        run = True
    station = station_due(read_snapshot("data/rain_accuracy.json"), now)
    if run and not station and trigger in ("schedule", "workflow_run") and recent_attempt(diagnostics, now):
        run = False
    due = run or station
    print("Schedule:", event.get("schedule"), "local:", now.astimezone(LOCAL).isoformat(),
          "slot:", window(now, 30).isoformat(), "collect:", due, "forecast:", run)
    if not due:
        print("Coleta já concluída nesta janela. Nenhuma atualização necessária.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("due=" + str(due).lower(), file=output)
        print("forecast=" + str(run).lower(), file=output)
