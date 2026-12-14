"""Daily rain audit: completeness, local time, true gauges and fair ranking."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
import pandas as pd
import requests

import daily_rain_audit as audit

from daily_rain_audit import (
    START, MODELS, aggregate, line26_observed, completed_days,
    day_chunks, hourly_to_daily, request_model,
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

    def test_complete_line26_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "line26_daily.json"
            verified = {"date": "2026-12-01", "mm": 12.0,
                        "coverage": "24/24", "verified": True,
                        "source": "WeatherLink v2 Historic (ISS)"}
            def put(day):
                path.write_text(json.dumps({
                    "station": audit.STATION,
                    "station_uuid": "2fd50acd-d02b-4b69-9214-0fa4de00f703",
                    "days": [day]}), encoding="utf-8")
            put(verified)
            self.assertEqual(line26_observed(self.days, path)["2026-12-01"]["mm"], 12)
            put({**verified, "coverage": "near-midnight", "verified": False})
            self.assertEqual(line26_observed(self.days, path), {})
            put({**verified, "coverage": "24/24", "verified": False})
            self.assertEqual(line26_observed(self.days, path), {})
            path.write_text(json.dumps({
                "station": audit.STATION, "station_uuid": "wrong",
                "days": [verified]}))
            self.assertEqual(line26_observed(self.days, path), {})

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
            "2026-12-01": {"mm": 42.0, "station": "SIMAGRORS064-FETAG-LINHA 26",
                           "source": "INMET", "coverage": "24/24"}})
        self.assertEqual(report["common_days"], 1)
        self.assertEqual(report["days"][0]["best"], "GFS")
        self.assertEqual(report["scores"]["GFS"]["winning_days"], 1)

    def test_partial_models_never_scored(self):
        predictions = {key: {"2026-12-01": v}
                       for key,v in zip(MODELS, (88.3, 41.4, None))}
        report = aggregate(self.days, predictions, {
            "2026-12-01": {"mm": 42.0, "station": "SIMAGRORS064-FETAG-LINHA 26",
                           "source": "INMET", "coverage": "24/24"}})
        self.assertEqual(report["common_days"], 0)
        self.assertEqual(report["days"][0]["status"], "Previsão incompleta")

    def test_validated_gauge_and_forecasts_survive_failed_refresh(self):
        predictions = {key: {"2026-12-01": 12.0} for key in MODELS}
        first = aggregate(self.days, predictions, {
            "2026-12-01": {"mm": 12.0, "station": "SIMAGRORS064-FETAG-LINHA 26",
                           "source": "INMET", "coverage": "24/24"}})
        invalid_refresh = {key: {"2026-12-01": float("nan")} for key in MODELS}
        second = aggregate(self.days, invalid_refresh, {}, prior=first)
        self.assertEqual(second["common_days"], 1)
        self.assertEqual(second["days"], first["days"])

    def test_other_station_or_incomplete_gauge_is_never_scored(self):
        predictions = {key: {"2026-12-01": 12.0} for key in MODELS}
        for station, coverage, source in (("A123", "24/24", "INMET"),
                                           ("SIMAGRORS064-FETAG-LINHA 26", "23/24", "INMET"),
                                           ("SIMAGRORS064-FETAG-LINHA 26", "24/24", "")):
            with self.subTest(station=station, coverage=coverage, source=source):
                report = aggregate(self.days, predictions, {
                    "2026-12-01": {"mm": 12.0, "station": station,
                                   "source": source, "coverage": coverage}})
                self.assertEqual(report["common_days"], 0)
                self.assertIsNone(report["days"][0]["observed_mm"])

    def test_missing_date_chunks_are_bounded_and_skip_cached_gaps(self):
        days = [self.day + timedelta(days=i) for i in range(10)]
        days += [self.day + timedelta(days=20)]
        chunks = list(day_chunks(days))
        self.assertEqual([len(x) for x in chunks], [7, 3, 1])
        self.assertEqual([day for chunk in chunks for day in chunk], days)

    def test_retry_transient_server_error_once(self):
        failed = Mock()
        failed.status_code = 503
        failed.raise_for_status.side_effect = requests.HTTPError(response=failed)
        success = Mock()
        success.json.return_value = {"hourly": {
            "time": [x.isoformat() for x in self.stamps],
            "precipitation_previous_day1": [1.0] * 24}}
        fake = Mock()
        fake.get.side_effect = [failed, success]
        with patch.object(audit.time, "sleep") as sleep:
            self.assertEqual(request_model("icon_global", self.days, fake)["2026-12-01"], 24)
        self.assertEqual(fake.get.call_count, 2)
        sleep.assert_called_once_with(2)

    def test_quota_error_is_not_retried(self):
        failed = Mock()
        failed.status_code = 429
        failed.raise_for_status.side_effect = requests.HTTPError(response=failed)
        fake = Mock()
        fake.get.return_value = failed
        with patch.object(audit.time, "sleep") as sleep:
            with self.assertRaises(requests.HTTPError):
                request_model("icon_global", self.days, fake)
        self.assertEqual(fake.get.call_count, 1)
        sleep.assert_not_called()

    def test_collection_stops_after_quota_error_and_preserves_cache(self):
        cached = aggregate(self.days, {key: {"2026-12-01": 2.0} for key in MODELS}, {})
        response = Mock(status_code=429)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "audit.json"
            path.write_text(json.dumps(cached))
            with patch.object(audit, "OUT", path), \
                    patch.object(audit, "completed_days", return_value=self.days), \
                    patch.object(audit, "line26_observed", return_value={}), \
                    patch.object(audit, "request_model", side_effect=requests.HTTPError(response=response)) as request:
                audit.collect()
            saved = json.loads(path.read_text())
        self.assertEqual(request.call_count, 1)
        self.assertEqual(saved["available_models"], {"ICON": 1, "GFS": 1, "JMA": 1})
        self.assertIn("suspensa", saved["retrieval_errors"]["GFS"])

    def test_daily_amount_above_hourly_limit_is_retained(self):
        predictions = {key: {"2026-12-01": 600.0} for key in MODELS}
        report = aggregate(self.days, predictions, {
            "2026-12-01": {"mm": 600.0, "station": "SIMAGRORS064-FETAG-LINHA 26",
                           "source": "INMET", "coverage": "24/24"}})
        self.assertEqual(report["common_days"], 1)
        self.assertEqual(report["days"][0]["models"]["ICON"], 600.0)

    def test_observation_diagnostic_keeps_rain_timestamp_and_rejects_wrong_station(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "line26_daily.json"
            verified = {"date": "2026-12-13", "mm": 10,
                        "coverage": "24/24", "verified": True,
                        "source": "WeatherLink v2 Historic",
                        "observed_utc": "2026-12-14T03:00:00Z"}
            body = {"station": audit.STATION,
                    "station_uuid": "2fd50acd-d02b-4b69-9214-0fa4de00f703",
                    "checked_utc": "2026-12-14T11:00:00Z",
                    "days": [verified]}
            path.write_text(json.dumps(body))
            status = audit.observation_status(path)
            self.assertEqual(status["last_verified_rain_utc"], verified["observed_utc"])
            body["station_uuid"] = "wrong"
            path.write_text(json.dumps(body))
            self.assertIsNone(audit.observation_status(path)["last_verified_rain_utc"])


if __name__ == "__main__":
    unittest.main()
