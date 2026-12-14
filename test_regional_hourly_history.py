"""Tests for hourly regional rain recovery, dedup and missing-hour hygiene."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from regional_hourly_history import (
    HISTORIC_QUERY, append_records, daily_coverage, parse_historic,
    recent_history, variables,
)

NOW = pd.Timestamp("2026-12-13T15:00:00Z")
START = pd.Timestamp("2026-12-13T09:00:00Z")
END = pd.Timestamp("2026-12-13T14:00:00Z")
PAN = "DCRS-00023"
IJUI = "DCRS-00130"


def payload(*items):
    return {"data": {"historic": {"items": list(items), "totalCount": len(items)}}}


def point(time, amount, code=PAN):
    return {"ts": time, "chuva_mm": amount, "codigo": code}


class RegionalHistoryTests(unittest.TestCase):
    def test_documented_query_and_variables(self):
        self.assertIn("query Historic(", HISTORIC_QUERY)
        self.assertIn("opts: { ordenacao: ASC }", HISTORIC_QUERY)
        v = variables(PAN, START, END)
        self.assertEqual(v["interval"], "HOUR_1")
        self.assertEqual(v["startDate"], "2026-12-13 06:00:00")
        self.assertEqual(v["endDate"], "2026-12-13 11:00:00")

    def test_rejects_wrong_station_and_long_window(self):
        with self.assertRaises(ValueError):
            variables("unknown", START, END)
        with self.assertRaises(ValueError):
            variables(PAN, START, START + pd.Timedelta(days=2))

    def test_zero_is_valid_and_missing_is_not_zero(self):
        out = parse_historic(payload(point("2026-12-13T08:00:00", 0),
                                    point("2026-12-13T09:00:00", None)),
                             PAN, START, END, NOW)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["rain_hour_mm"], 0.0)

    def test_rejects_incomplete_future_and_other_station(self):
        out = parse_historic(payload(point("2026-12-13T10:00:00", 2.3),
                                    point("2026-12-13T11:00:00", 1.0),
                                    point("2026-12-13T08:00:00", 7, IJUI),
                                    point("2026-12-13T09:30:00", 7),
                                    point("2026-12-13T07:00:00", -1)),
                             PAN, START, END, NOW)
        self.assertEqual([r["rain_hour_mm"] for r in out], [2.3])

    def test_missing_historic_is_an_error(self):
        with self.assertRaises(ValueError):
            parse_historic({}, PAN, START, END, NOW)
        with self.assertRaises(ValueError):
            parse_historic({"errors": [{"message": "QUERY_NOT_ALLOWED"}]},
                           PAN, START, END, NOW)

    def test_idempotent_hourly_archive(self):
        records = parse_historic(payload(point("2026-12-13T08:00:00", 2.3)),
                                 PAN, START, END, NOW)
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            self.assertEqual(append_records(records, root)["added"], 1)
            self.assertEqual(append_records(records, root)["added"], 0)
            rows = recent_history(root=root, days=1, now=NOW)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["rain_hour_mm"], 2.3)

    def test_daily_total_needs_exactly_24_hours(self):
        day = pd.Timestamp("2026-12-12T00:00:00", tz="America/Sao_Paulo")
        records = [{"city": "Panambi", "time": day + pd.Timedelta(hours=i),
                    "rain_hour_mm": 1} for i in range(23)]
        self.assertIsNone(daily_coverage(records)[0]["rain_day_mm"])
        self.assertEqual(daily_coverage(records)[0]["observed_hours"], 23)
        records.append({"city": "Panambi", "time": day+pd.Timedelta(hours=23),
                        "rain_hour_mm": 1})
        self.assertEqual(daily_coverage(records)[0]["rain_day_mm"], 24)

    def test_sparse_archives_do_not_become_false_zeros(self):
        records = parse_historic(payload(point("2026-12-13T08:00:00", 0)),
                                 PAN, START, END, NOW)
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            append_records(records, root)
            rows = recent_history(root=root, days=1, now=NOW)
            self.assertEqual(len(rows), 1)
            self.assertIsNone(daily_coverage(rows)[0]["rain_day_mm"])


if __name__ == "__main__":
    unittest.main()
