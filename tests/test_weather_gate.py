import unittest
from datetime import datetime, timedelta, timezone
from weather_gate import should_collect, EXTRA, MODELS
from weather_health import periods, FIELDS
import pandas as pd


def snapshot(now):
    first, end = periods(now)
    times = pd.date_range(first, end, freq="h")
    fields = {field: [{"time": t.isoformat(), **dict.fromkeys(
        MODELS if field == "precipitation" else MODELS[:3], 0.0)} for t in times] for field in FIELDS}
    data = {"comparison": fields, "generated_utc": now.isoformat()}
    diag = {"published_utc": now.isoformat(), "source_checks": {m: {"state": "ok"} for m in MODELS}}
    return data, diag


class WeatherGateTests(unittest.TestCase):
    def test_schedule(self):
        now = datetime.now(timezone.utc)
        data, diag = snapshot(now)
        for age in [0, 29, 30, 74, 75, 120]:
            data["generated_utc"] = diag["published_utc"] = (now - timedelta(minutes=age)).isoformat()
            for event, cron, expected in [
                ("schedule", EXTRA, age >= 75),
                ("schedule", "23 * * * *", age >= 30),
                ("schedule", "50 2 * * *", True),
                ("schedule", "45 3 * * *", True),
                ("push", None, True),
                ("workflow_dispatch", None, True),
            ]:
                self.assertEqual(should_collect(event, cron, now, data, diag), expected)

    def test_invalid_timestamp(self):
        for data in [{}, {"generated_utc": "invalid"}, {"generated_utc": None}]:
            self.assertTrue(should_collect("schedule", EXTRA, datetime.now(timezone.utc), data, {}))

    def test_recent_incomplete_or_invalid(self):
        now = datetime.now(timezone.utc)
        for model in MODELS:
            data, diag = snapshot(now)
            data["comparison"]["precipitation"][-1][model] = None
            for cron in (EXTRA, "23 * * * *"):
                self.assertTrue(should_collect("schedule", cron, now, data, diag))
        data, diag = snapshot(now)
        data["comparison"]["temperature_2m"][1][MODELS[0]] = 400
        self.assertTrue(should_collect("schedule", EXTRA, now, data, diag))

    def test_previous_preserved_and_missing_diagnostics(self):
        now = datetime.now(timezone.utc)
        data, diag = snapshot(now)
        for broken in ({}, dict(diag, published_utc=None), dict(diag, forecast_errors={MODELS[1]: "429"})):
            self.assertTrue(should_collect("schedule", EXTRA, now, data, broken))
        diag["source_checks"]["cptec_wrf"]["state"] = "partial"
        self.assertTrue(should_collect("schedule", EXTRA, now, data, diag))

    def test_rollover(self):
        now = datetime(2026, 12, 22, 2, 55, tzinfo=timezone.utc)
        data, diag = snapshot(now)
        self.assertTrue(should_collect("schedule", EXTRA, now + timedelta(minutes=10), data, diag))
