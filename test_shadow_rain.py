import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import shadow_rain as s


class TestShadow(unittest.TestCase):
    day = "2026-12-20"

    def test_local_midnight_and_missing_hours(self):
        times = pd.date_range("2026-12-20T03:00Z", periods=25, freq="h")
        body = {"hourly": {"time": times.astype(str).tolist(), "precipitation": [99]+[0]*23+[4]},
                "hourly_units": {"precipitation": "mm"}, "utc_offset_seconds": 0}
        self.assertEqual(s.total(body, "model", self.day), 4)
        body["hourly"]["precipitation"][1] = None
        with self.assertRaises(ValueError):
            s.total(body, "model", self.day)

    def test_freeze_and_fair_comparison(self):
        sample = {"mm": 1, "collected_utc": "2026-12-20T02:59Z"}
        self.assertFalse(s.usable(self.day, dict(sample, collected_utc="2026-12-20T03:00Z")))
        row = {"samples": {"AIFS": sample}}
        data = {"days": {self.day: row}}
        ref = {"forecast": dict.fromkeys(s.MODELS, 2), "issued_utc": sample["collected_utc"],
               "line26_closed_mm": 4}
        ledger = {"days": {self.day: ref}}
        s.evaluate(data, ledger, "2026-12-22T00:00Z")
        self.assertNotIn("result", row)
        with patch.object(s, "eligible", return_value=True):
            s.evaluate(data, ledger, None)
            self.assertEqual(data["individual"]["AIFS"]["mae_mm"], 3)
            self.assertFalse(data["common"]["30"]["scores"])
            row["samples"]["AICON"] = dict(sample, mm=4)
            s.evaluate(data, ledger, None)
            scores = data["common"]["30"]["scores"]
            self.assertEqual(len(scores), 6)
            self.assertEqual(scores[0]["model"], "AICON")
            self.assertEqual(row["result"]["error_mm"]["AIFS"], -3)

    def test_retry(self):
        with patch.object(s.requests, "get", side_effect=[s.requests.Timeout(), s.requests.Timeout(),
                                                         s.requests.Timeout()]) as get, patch.object(s.time, "sleep"):
            with self.assertRaises(s.requests.Timeout):
                s.fetch("test", self.day)
            self.assertEqual(get.call_count, 3)

    def test_isolate_failed_source(self):
        def fake(model, day):
            if model == s.EXPERIMENTS["AICON"]:
                raise ValueError("test outage")
            return {"mm": 0, "collected_utc": (s.bounds(day)[0]-pd.Timedelta('2h')).isoformat()}
        with tempfile.TemporaryDirectory() as folder, patch("builtins.print"), patch.object(s, "fetch", fake), \
                patch.object(s, "OUTPUT", Path(folder)/"out.json"), \
                patch.object(s, "load", return_value={"days": {}}):
            s.main()
            before = json.loads(s.OUTPUT.read_text())
            self.assertIn("AICON", before["errors"])
            self.assertEqual(next(iter(before["days"].values()))["samples"]["AIFS"]["mm"], 0)
            with patch.object(s, "fetch", side_effect=ValueError("offline")):
                s.main()
            self.assertEqual(json.loads(s.OUTPUT.read_text())["days"], before["days"])
