import unittest
from unittest.mock import patch
from datetime import timedelta

import pandas as pd
import requests

import engine
import sky
import wrf_rain as wrf
from weather_gate import recent_attempt
from weather_health import periods, collection_issues

NOW = pd.Timestamp("2026-12-28T10:00Z")
START, END = periods(NOW)


class RecoveryTests(unittest.TestCase):
    def test_icon_only_if_strict_improvement(self):
        full = pd.DataFrame(1., index=pd.date_range(START, END, freq="h"), columns=list(engine.VARIABLES))
        gap = full.iloc[:-1]
        with patch.object(engine, "fetch_model", return_value=(full, [])) as fetch:
            self.assertIs(engine.retry_icon(full, NOW), full)
            fetch.assert_not_called()
            self.assertIs(engine.retry_icon(gap, NOW), full)
            fetch.assert_called_once_with("dwd_icon_global")
            fetch.return_value = (full.iloc[1:], [])
            self.assertIs(engine.retry_icon(gap, NOW), gap)
            fetch.side_effect = requests.Timeout()
            self.assertIs(engine.retry_icon(gap, NOW), gap)

    def test_sky_gaps_by_source(self):
        idx = pd.date_range(START, END, freq="h").tz_convert(sky.TZ)
        frame = pd.DataFrame({"cloud_cover": 40.}, index=idx)
        def fetch(model):
            return frame.iloc[:-3] if model == "icon_global" else frame
        with patch.object(sky, "fetch_sky_model", side_effect=fetch), patch.object(
                sky, "periods", return_value=(START, END)), patch.object(sky, "write_json") as save:
            sky.save_snapshot()
            diag = save.call_args_list[0].args[1]
        self.assertEqual(diag["complete_models"], 2)
        self.assertEqual(diag["consensus_hours"], diag["expected_hours"])
        self.assertNotIn("Nebulosidade: coleta incompleta", collection_issues({}, {}, diag, NOW))
        diag["consensus_hours"] -= 1
        self.assertIn("Nebulosidade: coleta incompleta", collection_issues({}, {}, diag, NOW))

    def test_retry_cooldown_stops_at_next_slot(self):
        stamp = {"attempted_utc": NOW.isoformat()}
        self.assertTrue(recent_attempt(stamp, NOW + timedelta(minutes=9)))
        self.assertFalse(recent_attempt(stamp, NOW + timedelta(minutes=11)))
        stamp = {"attempted_utc": (NOW - timedelta(minutes=2)).isoformat()}
        self.assertFalse(recent_attempt(stamp, NOW))

    def test_wrf_partial_first_run_and_retry(self):
        attempts = []
        def read_value(session, prefix, index, slot, run, step):
            if step == 40 and run == NOW.floor("12h"):
                raise requests.Timeout("missing")
            return float(step)
        with patch.object(wrf, "eccodes") as codes, patch.object(wrf, "_read", return_value=b""), \
                patch.object(wrf, "_precipitation_slot", return_value=3), \
                patch.object(wrf, "_index_header", return_value=(0,0,200)), \
                patch.object(wrf, "_indexed_precipitation", side_effect=read_value):
            codes.CodesInternalError = RuntimeError
            best = wrf.collect_hourly({}, NOW, attempts)
        self.assertEqual(attempts[0]["retried_steps"], [40])
        self.assertEqual(len(attempts), 2)
        self.assertEqual(pd.Timestamp(best["run_utc"]), NOW.floor("12h") - wrf.CYCLE)
        self.assertEqual(len(wrf.hourly_rain(best, NOW)), 161)
