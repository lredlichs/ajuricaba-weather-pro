"""Offline tests for archival rain observations (separate from Ajuricaba)."""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from regional_rain_archive import append_records, observation_records, recent_history

NOW = pd.Timestamp("2026-12-12T23:00:00Z")


def regional_report(value=2.5, state="Recente e homologada", when="2026-12-12T19:50:00-03:00"):
    return {
        "state": "Consulta realizada",
        "stations": [{
            "code": "DCRS-00023", "name": "Panambi",
            "distance_km": 18.9, "state": state,
            "observed_local": when, "rain_1h_mm": value, "rain_3h_mm": 4.0,
        }],
    }


class ArchiveTests(unittest.TestCase):
    def test_only_recent_homologated(self):
        self.assertEqual(len(observation_records(regional_report(), now=NOW)), 1)
        self.assertEqual(observation_records(regional_report(state="Atrasada"), now=NOW), [])
        self.assertEqual(observation_records(regional_report(when="2026-12-12T17:00:00-03:00"), now=NOW), [])
        self.assertEqual(observation_records({"state": "API indisponível"}, now=NOW), [])

    def test_zero_is_measured_not_missing(self):
        records = observation_records(regional_report(value=0), now=NOW)
        self.assertEqual(records[0]["rain_1h_mm"], 0)

    def test_idempotent_archive_and_history(self):
        records = observation_records(regional_report(), now=NOW)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = append_records(records, root=root)
            second = append_records(records, root=root)
            self.assertEqual(first["added"], 1)
            self.assertEqual(second["added"], 0)
            self.assertEqual(len(list(root.glob("*.json"))), 1)
            history = recent_history(root=root, days=1, now=NOW)
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["rain_1h_mm"], 2.5)

    def test_different_stations_same_time(self):
        records = observation_records(regional_report(), now=NOW)
        other = {**records[0], "station_code": "DCRS-00130", "city": "Ijuí"}
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(append_records(records + [other], root=Path(folder))["added"], 2)

    def test_missing_gap_never_filled(self):
        records = observation_records(regional_report(), now=NOW)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            append_records(records, root=root)
            history = recent_history(root=root, days=1, now=NOW)
            self.assertEqual(len(history), 1)
            self.assertNotIn("rain_3h_mm", history[0])

    def test_observation_outside_period_filtered(self):
        records = observation_records(regional_report(), now=NOW)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            append_records(records, root=root)
            self.assertEqual(recent_history(root=root, days=1, now=NOW + pd.Timedelta(days=8)), [])


if __name__ == "__main__":
    unittest.main()
