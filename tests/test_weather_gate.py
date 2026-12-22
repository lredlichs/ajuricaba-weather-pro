import unittest
from forecast_site import LOCATION
from datetime import datetime, timedelta, timezone
from weather_gate import should_collect, SCHEDULE, MODELS, last_success, station_success, clock_labels
from weather_health import periods, FIELDS
import pandas as pd


def snapshot(now):
    first, end = periods(now)
    times = pd.date_range(first, end, freq="h")
    fields = {field: [{"time": t.isoformat(), **dict.fromkeys(
        MODELS if field == "precipitation" else MODELS[:3], 0.0)} for t in times] for field in FIELDS}
    run = pd.Timestamp(now).floor("h")
    wrf = {"run_utc":run.isoformat(), "collected_utc":now.isoformat(),
           "accumulations":{str(i):0.0 for i in range(200)}}
    data = {"location": LOCATION, "comparison": fields, "wrf":wrf, "generated_utc": now.isoformat()}
    diag = {"forecast_state": "Dados coletados", "published_utc": now.isoformat(), "source_checks": {m: {"state": "ok"} for m in MODELS}}
    return data, diag


class WeatherGateTests(unittest.TestCase):
    def test_pre_cutoff_and_wrf_retry(self):
        first = datetime(2026,12,22,21,4,tzinfo=timezone.utc)
        d, diag = snapshot(first)
        due = first.replace(hour=23,minute=30)
        self.assertEqual(clock_labels(None, first, 180)[1], "18:07")
        self.assertTrue(should_collect("schedule", SCHEDULE,due-timedelta(seconds=1),d,diag))
        d, diag = snapshot(due-timedelta(minutes=23))
        self.assertFalse(should_collect("workflow_run", None,due-timedelta(seconds=1),d,diag))
        self.assertTrue(should_collect("schedule", SCHEDULE,due,d,diag))
        d, diag = snapshot(due)
        self.assertFalse(should_collect("schedule", SCHEDULE,due+timedelta(minutes=12),d,diag))
        self.assertTrue(should_collect("schedule", SCHEDULE,due+timedelta(minutes=30),d,diag))
        d["wrf"]["accumulations"]["5"] = 1
        self.assertTrue(should_collect("schedule", SCHEDULE,due,d,diag))
        d["wrf"]["accumulations"] = {}
        self.assertTrue(should_collect("schedule", SCHEDULE,due,d,diag))

    def test_schedule(self):
        start = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
        data, diag = snapshot(start)
        for offset in [0, 30, 60, 90, 120, 150, 179, 180, 210]:
            now = start + timedelta(minutes=offset)
            self.assertEqual(should_collect("schedule", SCHEDULE, now, data, diag), offset >= 180)
        for event in ("push", "workflow_dispatch"):
            self.assertTrue(should_collect(event, None, start, data, diag))

    def test_delayed_runs_keep_regular_slots(self):
        now = datetime(2026, 12, 22, 14, 58, tzinfo=timezone.utc)
        data, diag = snapshot(now)
        self.assertTrue(should_collect("schedule", SCHEDULE, now + timedelta(minutes=3), data, diag))
        self.assertEqual(clock_labels(now.isoformat(), now, 180), ("11:58", "12:07"))

    def test_independent_clocks_and_rollover(self):
        now = datetime(2026, 12, 22, 12, 30, tzinfo=timezone.utc)
        self.assertEqual(clock_labels(now.isoformat(), now, 30), ("09:30", "09:37"))
        self.assertEqual(clock_labels(None, now, 180), ("—", "12:07"))
        late = datetime(2026, 12, 23, 2, 44, tzinfo=timezone.utc)
        for mins in (30, 180):
            self.assertEqual(clock_labels(None, late, mins)[1], "00:07")
        after = late + timedelta(minutes=16)
        self.assertEqual(clock_labels(late.isoformat(), after, 180), ("22/12 23:44", "00:07"))

    def test_failed_attempts_keep_previous_success(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(hours=1)).isoformat()
        data, diag = snapshot(now)
        diag["last_success_utc"] = old
        self.assertEqual(last_success(diag), data["generated_utc"])
        diag["source_checks"]["cptec_wrf"]["state"] = "partial"
        self.assertEqual(last_success(diag), old)
        ledger = {"station_health": {"state": "partial", "accepted": True},
                  "updated_utc": now.isoformat(), "last_success_utc": old}
        self.assertEqual(station_success(ledger), old)
        ledger["station_health"]["state"] = "ok"
        self.assertEqual(station_success(ledger), now.isoformat())

    def test_invalid_timestamp(self):
        for data in [{}, {"generated_utc": "invalid"}, {"generated_utc": None}]:
            self.assertTrue(should_collect("schedule", SCHEDULE, datetime.now(timezone.utc), data, {}))

    def test_recent_incomplete_or_invalid(self):
        now = datetime.now(timezone.utc)
        for model in MODELS:
            data, diag = snapshot(now)
            data["comparison"]["precipitation"][-1][model] = None
            self.assertTrue(should_collect("schedule", SCHEDULE, now, data, diag))
        data, diag = snapshot(now)
        data["comparison"]["temperature_2m"][1][MODELS[0]] = 400
        self.assertTrue(should_collect("schedule", SCHEDULE, now, data, diag))

    def test_previous_preserved_and_missing_diagnostics(self):
        now = datetime.now(timezone.utc)
        data, diag = snapshot(now)
        for broken in ({}, dict(diag, published_utc=None), dict(diag, forecast_errors={MODELS[1]: "429"})):
            self.assertTrue(should_collect("schedule", SCHEDULE, now, data, broken))
        diag["source_checks"]["cptec_wrf"]["state"] = "partial"
        self.assertTrue(should_collect("schedule", SCHEDULE, now, data, diag))

    def test_rollover(self):
        now = datetime(2026, 12, 22, 2, 55, tzinfo=timezone.utc)
        data, diag = snapshot(now)
        self.assertTrue(should_collect("schedule", SCHEDULE, now + timedelta(minutes=10), data, diag))

    def test_backup_and_delayed_primary_share_a_slot(self):
        from weather_gate import station_due
        saved = datetime(2026,12,22,23,32,tzinfo=timezone.utc)
        d = {"updated_utc": saved.isoformat(), "station_health":{"state":"ok","accepted":True}}
        self.assertFalse(station_due(d,saved+timedelta(minutes=9)))
        self.assertFalse(station_due(d,saved+timedelta(minutes=27)))
        self.assertTrue(station_due(d,saved+timedelta(minutes=28)))
        self.assertTrue(station_due(d,saved-timedelta(seconds=1)))
        self.assertTrue(station_due({},saved))
        d["station_health"]["accepted"] = False
        self.assertTrue(station_due(d,saved))

    def test_evening_recovery_and_site_change(self):
        evening = datetime(2026,12,22,23,7,tzinfo=timezone.utc)
        early = evening - timedelta(hours=2)
        data, diag = snapshot(early)
        self.assertEqual(clock_labels(None,early,180)[1], "20:07")
        self.assertTrue(should_collect("workflow_run",None,evening,data,diag))
        data, diag = snapshot(evening)
        self.assertFalse(should_collect("workflow_run",None,evening,data,diag))
        self.assertEqual(clock_labels(None,evening,180)[1], "20:37")
        data.pop("location")
        self.assertTrue(should_collect("schedule",SCHEDULE,evening,data,diag))
