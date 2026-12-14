"""Current forecast parsing and snapshot persistence."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from engine import VARIABLES, hourly_frame, fetch_model
from collect import frame_payload, write_json, read_json


class EngineTest(unittest.TestCase):
    def test_hourly_format_and_missing_field(self):
        body = {"hourly": {"time": ["2026-01-01T00:00", "2026-01-01T01:00"], "temperature_2m": [20, None]}}
        df = hourly_frame(body, "icon_global", ["temperature_2m", "precipitation"])
        self.assertEqual(str(df.index.tz), "UTC")
        self.assertTrue(df.precipitation.isna().all())
        self.assertTrue(pd.isna(df.temperature_2m.iloc[1]))
        self.assertIsNone(frame_payload(df)[1]["temperature_2m"])
        json.dumps(frame_payload(df), allow_nan=False)

    def test_only_current_endpoint(self):
        response = {"hourly": {"time": ["2026-12-14T00:00"], "temperature_2m": [20]}}
        with patch("engine.fetch_json", return_value=response) as fetch:
            frame, warnings = fetch_model("icon_global")
        url, params = fetch.call_args.args
        self.assertEqual(url, "https://api.open-meteo.com/v1/forecast")
        self.assertEqual(params["forecast_days"], 8)
        self.assertEqual(set(params["hourly"].split(",")), set(VARIABLES))
        self.assertNotIn("start_date", params)
        self.assertEqual(warnings, [])
        self.assertEqual(frame.iloc[0]["temperature_2m"], 20)

    def test_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "data" / "result.json"
            write_json(p, {"test": 42})
            self.assertEqual(read_json(p), {"test": 42})


if __name__ == "__main__":
    unittest.main()
