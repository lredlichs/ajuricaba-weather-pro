"""Decide after concurrency lock and checkout, using the last published forecast."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

EXTRA = "8,38,53 * * * *"


def should_collect(event, schedule, now, latest):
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
    # Avoid a redundant hourly run just after a successful recovery.
    return age < 0 or age >= (75 if recovery else 30) * 60


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    try:
        latest = json.loads(Path("data/latest.json").read_text())
    except (OSError, ValueError):
        latest = {}
    now = datetime.now(timezone.utc)
    run = should_collect(os.environ["GITHUB_EVENT_NAME"], event.get("schedule"),
                         now, latest)
    print("UTC:", now.isoformat(), "collect:", run)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("run=" + str(run).lower(), file=output)
