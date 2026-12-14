import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from line26_simagro import STATION, CODE, normalize, merge, collect

NOW = datetime(2026, 12, 14, 18, 30, tzinfo=timezone.utc)
TODAY = date(2026, 12, 14)
FIRST = date(2026, 12, 8)


def record(day="2026-12-13", mm=16.4, count=96, station=STATION):
    return {"stid": station, "Data": day + "T00:00:00",
            "prec_accum": mm, "prec_data_count": count}


class Response:
    def __init__(self, status, data=None, headers=None):
        self.status_code = status
        self.data = data
        self.headers = headers or {}

    def json(self):
        return self.data


class Session:
    def __init__(self, res):
        self.res = res
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.res


class SimagroTest(unittest.TestCase):
    def test_count_and_day_basis(self):
        rows = normalize([record(), record("2026-12-14", 75.4, 89),
                          record("2026-12-10", 4.6, 91)], FIRST, TODAY, TODAY)
        self.assertEqual(rows["2026-12-13"]["mm"], 16.4)
        self.assertFalse(rows["2026-12-13"]["partial"])
        self.assertFalse(rows["2026-12-13"]["verified_24h"])
        self.assertTrue(rows["2026-12-14"]["partial"])
        self.assertTrue(rows["2026-12-10"]["partial"])

    def test_bad_identity_and_duplicate(self):
        for payload in ([record(station="OTHER")], [record(), record(mm=2)],
                        [record("2026-12-15")], [record(mm=None)], []):
            with self.assertRaises(ValueError):
                normalize(payload, FIRST, TODAY, TODAY)

    def test_preserve_better_record_and_history(self):
        original = normalize([record()], FIRST, TODAY, TODAY)
        later = normalize([record(mm=0, count=80), record("2026-12-14", 75.4, 89)],
                          FIRST, TODAY, TODAY)
        merged = merge({"days": list(original.values())}, later)
        self.assertEqual(merged["days"][0]["mm"], 16.4)
        self.assertEqual(len(merged["days"]), 2)

    def test_collect_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text(json.dumps({"station_code": CODE, "station_id": STATION, "days": []}))
            session = Session(Response(200, [record(), record("2026-12-14", 75.4, 89)]))
            doc = collect(path, NOW, session)
            self.assertEqual(len(session.calls), 1)
            self.assertEqual(len(doc["days"]), 2)
            self.assertEqual(doc["last_success_utc"], NOW.isoformat())
            limited = Session(Response(429, headers={"Retry-After": "172800"}))
            doc = collect(path, NOW, limited)
            self.assertEqual(doc["retry_not_before_utc"], "2026-12-16T18:30:00+00:00")
            self.assertEqual(len(doc["days"]), 2)
            collect(path, NOW, limited)
            self.assertEqual(len(limited.calls), 1)

    def test_forbidden_suspends(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text(json.dumps({"station_code": CODE, "station_id": STATION, "days": []}))
            session = Session(Response(403))
            self.assertTrue(collect(path, NOW, session)["access_blocked"])
            collect(path, NOW, session)
            self.assertEqual(len(session.calls), 1)


if __name__ == "__main__":
    unittest.main()
