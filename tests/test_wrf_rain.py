import struct
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pandas as pd
import requests

import wrf_rain


UTC = timezone.utc


class WrfRainTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 15, 14, tzinfo=UTC)
        self.end = datetime(2026, 12, 16, 3, tzinfo=UTC)
        self.descriptor = b"""vars 3
TMPsfc 0,1,0 0,0,0 ** Surface temperature
TESTprs 2,100 0,0,0 ** Two pressure levels
APCPsfc 0,1,0 0,1,8,1 ** Surface precipitation
endvars
"""

    def test_slot_counts_surface_fields_and_pressure_levels(self):
        self.assertEqual(wrf_rain._precipitation_slot(self.descriptor.decode()), 3)

    def test_index_offset(self):
        index = struct.pack("<14i", 3, 0, 4, 1, 1, 8, 0, 1, 54, 1, 90, 1, 165, 1)
        self.assertEqual(wrf_rain._field_offset(index, 3), 165)
        with self.assertRaises(ValueError):
            wrf_rain._field_offset(index[:-1], 3)

    @patch.object(wrf_rain, "_precipitation_at")
    @patch.object(wrf_rain, "_read")
    def test_uses_two_accumulations_from_same_run(self, read, precipitation):
        read.return_value = self.descriptor
        precipitation.side_effect = [0.044, 0.072]
        amount, run = wrf_rain.remaining_rain(self.start, self.end)
        self.assertAlmostEqual(amount, 0.028)
        self.assertEqual([call.args[3] for call in precipitation.call_args_list], [run, run])
        self.assertEqual([call.args[4] for call in precipitation.call_args_list], [self.start, self.end])

    @patch.object(wrf_rain, "_precipitation_at")
    @patch.object(wrf_rain, "_read")
    def test_missing_end_retries_both_values_in_previous_run(self, read, precipitation):
        read.return_value = self.descriptor
        precipitation.side_effect = [3.0, requests.HTTPError(), 8.0, 9.5]
        amount, run = wrf_rain.remaining_rain(self.start, self.end)
        self.assertEqual((amount, run.hour), (1.5, 0))
        self.assertEqual([call.args[3].hour for call in precipitation.call_args_list], [12, 12, 0, 0])

    @patch.object(wrf_rain, "_precipitation_at")
    @patch.object(wrf_rain, "_read")
    def test_missing_or_decreasing_accumulation_does_not_display_zero(self, read, precipitation):
        read.return_value = self.descriptor
        precipitation.side_effect = [2.0, 1.0, requests.HTTPError()]
        self.assertEqual(wrf_rain.remaining_rain(self.start, self.end), (None, None))

    def test_hourly_snapshot_does_not_fill_gaps_or_negative_differences(self):
        snapshot = {"run_utc": "2026-12-15T00:00:00Z", "collected_utc": "2026-12-15T10:00:00Z",
                    "accumulations": {"14": 3.0, "15": 3.25, "17": 6.0, "18": 6.0, "19": 5.0}}
        series = wrf_rain.hourly_rain(snapshot, pd.Timestamp("2026-12-15T10:05Z"))
        self.assertEqual(list(series.index.hour), [15, 18])
        self.assertEqual(list(series), [0.25, 0.0])
        self.assertTrue(wrf_rain.hourly_rain(snapshot, pd.Timestamp("2026-12-16T13:00Z")).empty)

    @patch.object(wrf_rain, "_read")
    def test_partial_hour_is_not_accepted(self, read):
        self.assertEqual(wrf_rain.remaining_rain(self.start + timedelta(minutes=1), self.end), (None, None))
        read.assert_not_called()

