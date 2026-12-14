"""Daily rain audit: completeness, local time, true gauges and fair ranking."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock
import pandas as pd

from daily_rain_audit import (
    START, MODELS, aggregate, b843_observed, completed_days,
    hourly_to_daily, request_model,
)


class DailyRainAuditTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 12, 1)
        self.days = [self.day]
        self.start = pd.Timestamp("2026-12-01T00:00:00-03:00")
        self.stamps = pd.date_range(self.start + pd.Timedelta(hours=1), periods=24, freq="h")

    def test_start_date_and_only_completed_days(self):
        self.assertEqual(START, self.day)
        self.assertEqual(completed_days(pd.Timestamp("2026-12-01T21:00:00Z")), [])
        self.assertEqual(completed_days(pd.Timestamp("2026-12-02T03:15:00Z")), [self.day])

    def test_precip_ends_hour_after_midnight(self):
        times = [x.tz_convert("UTC").isoformat() for x in self.stamps]
        self.assertEqual(hourly_to_daily(times, [1.0]*24, self.days), {"2026-12-01": 24.0})
        self.assertIsNone(hourly_to_daily(times, [1.0]*23+[None], self.days)["2026-12-01"])

    def test_request_single_model_previous_day1(self):
        times = [x.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M") for x in self.stamps]
        response = Mock()
        response.json.return_value = {"hourly": {"time": times, "precipitation_previous_day1": [2.0]*24}}
        fake = Mock()
        fake.get.return_value = response
        values = request_model("jma_gsm", self.days, session=fake)
        self.assertEqual(values["2026-12-01"], 48.0)
        request_kwargs = fake.get.call_args.kwargs
        self.assertEqual(request_kwargs["params"]["models"], "jma_gsm")
        self.assertEqual(request_kwargs["params"]["hourly"], "precipitation_previous_day1")

    def test_complete_b843_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            def write_readings(rows):
                (root/"2026-12.json").write_text(json.dumps({
                    "station": "B843", "rows": rows
                }))
            rows = [{"time": t.isoformat(), "precipitation": 0.5} for t in self.stamps]
            write_readings(rows)
            observed = b843_observed(self.days, root=root)
            self.assertEqual(observed["2026-12-01"]["mm"], 12.0)
            rows.pop()
            write_readings(rows)
            self.assertEqual(b843_observed(self.days, root=root), {})

    def test_no_observation_never_creates_winner(self):
        predictions = {key: {"2026-12-01": v}
                       for key,v in zip(MODELS, (88.3, 41.4, 41.19))}
        report = aggregate(self.days, predictions, {})
        self.assertEqual(report["common_days"], 0)
        self.assertIsNone(report["days"][0]["best"])
        self.assertIsNone(report["scores"]["ICON"]["daily_mae_mm"])
        self.assertEqual(report["days"][0]["status"], "Sem medição local completa")

    def test_real_observation_and_common_window(self):
        predictions = {key: {"2026-12-01": v}
                       for key,v in zip(MODELS, (88.3, 41.4, 41.19))}
        report = aggregate(self.days, predictions, {
            "2026-12-01": {"mm": 42.0, "station": "INMET B843",
                           "source": "INMET", "coverage": "24/24"}})
        self.assertEqual(report["common_days"], 1)
        self.assertEqual(report["days"][0]["best"], "GFS")
        self.assertEqual(report["scores"]["GFS"]["winning_days"], 1)

    def test_partial_models_never_scored(self):
        predictions = {key: {"2026-12-01": v}
                       for key,v in zip(MODELS, (88.3, 41.4, None))}
        report = aggregate(self.days, predictions, {
            "2026-12-01": {"mm": 42.0, "station": "INMET B843",
                           "source": "INMET", "coverage": "24/24"}})
        self.assertEqual(report["common_days"], 0)
        self.assertEqual(report["days"][0]["status"], "Previsão incompleta")


if __name__ == "__main__":
    unittest.main()
