"""Offline checks: Linha 26 daily rainfall identity, source and completeness."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from line26_daily import (STATION_LABEL, STATION_UUID, empty, sample_from,
                          save_snapshot, historic_total, store_verified, load)

NOW = pd.Timestamp("2026-12-14T02:57:00Z")  # Dec 13 23:57 BRT


class Linha26DailyTests(unittest.TestCase):
    def test_reject_wrong_station_and_stale_sample(self):
        correct = {"station": STATION_LABEL, "station_uuid": STATION_UUID,
                   "observed_utc": "2026-12-14T02:52:00Z", "rain_today_mm": 3.1}
        self.assertEqual(sample_from(correct, NOW)["mm"], 3.1)
        self.assertIsNone(sample_from({**correct, "station_uuid": "another"}, NOW))
        self.assertIsNone(sample_from({**correct, "observed_utc": "2026-12-14T01:30:00Z"}, NOW))
        self.assertIsNone(sample_from({**correct, "rain_today_mm": None}, NOW))
        self.assertIsNone(sample_from({**correct, "rain_today_mm": -1}, NOW))
        self.assertIsNone(sample_from({**correct, "observed_utc": "2026-12-14T03:05:00Z"}, NOW))

    def test_snapshot_is_provisional_not_verified(self):
        payload = empty()
        sample = {"date": "2026-12-13", "observed_utc": "2026-12-14T02:52:00Z",
                  "mm": 4.1, "source": "Estações RS"}
        save_snapshot(payload, sample)
        self.assertEqual(payload["days"][0]["coverage"], "near-midnight")
        self.assertFalse(payload["days"][0]["verified"])
        self.assertEqual(payload["days"][0]["mm"], 4.1)
        save_snapshot(payload, sample)
        self.assertEqual(len(payload["samples"]), 1)
        self.assertEqual(len(payload["days"]), 1)

    def test_afternoon_sample_not_finalized(self):
        payload = empty()
        save_snapshot(payload, {
            "date": "2026-12-13", "observed_utc": "2026-12-13T17:30:00Z",
            "mm": 7, "source": "Estações RS"})
        self.assertEqual(payload["days"], [])

    def test_verified_day_cannot_be_replaced_by_public(self):
        payload = empty()
        record = {"date": "2026-12-13", "mm": 14.5, "coverage": "24/24",
                  "verified": True, "source": "WeatherLink v2 Historic"}
        store_verified(payload, record)
        save_snapshot(payload, {
            "date": "2026-12-13", "observed_utc": "2026-12-14T02:55:00Z",
            "mm": 13, "source": "Estações RS"})
        self.assertEqual(payload["days"][0]["mm"], 14.5)

    def test_archive_complete_interval_and_missing_interval(self):
        day = date(2026, 12, 13)
        midnight = pd.Timestamp("2026-12-13T00:00:00-03:00").tz_convert("UTC")
        rows = [{"ts": int((midnight + pd.Timedelta(hours=i)).timestamp()),
                 "arch_int": 3600, "rainfall_mm": 0.5}
                for i in range(1, 25)]
        payload = {"sensors": [{"data_structure_type": 11, "lsid": 31, "data": rows}]}
        result = historic_total(payload, day)
        self.assertEqual(result["mm"], 12.0)
        self.assertEqual(result["coverage"], "24/24")
        self.assertTrue(result["verified"])
        payload["sensors"][0]["data"].pop()
        self.assertIsNone(historic_total(payload, day))

    def test_wrong_sensor_and_invalid_rain_never_scored(self):
        day = date(2026, 12, 13)
        midnight = pd.Timestamp("2026-12-13T00:00:00-03:00").tz_convert("UTC")
        rows = [{"ts": int((midnight + pd.Timedelta(hours=i)).timestamp()),
                 "arch_int": 3600, "rainfall_mm": 0.5}
                for i in range(1, 25)]
        invalid = {"sensors": [{"data_structure_type": 21, "data": rows}]}
        self.assertIsNone(historic_total(invalid, day))
        invalid["sensors"][0]["data_structure_type"] = 11
        rows[2]["rainfall_mm"] = None
        self.assertIsNone(historic_total(invalid, day))
        self.assertIsNone(historic_total({**invalid, "station_uuid": "wrong"}, day))

    def test_strict_loader_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "line26.json"
            path.write_text(json.dumps({**empty(), "station_uuid": "wrong"}))
            self.assertEqual(load(path), empty())


if __name__ == "__main__":
    unittest.main()
