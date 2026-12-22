"""Validation of separately presented ICON, GFS, ECMWF, and WRF precipitation."""
import unittest

import numpy as np
import pandas as pd

from operational import ICON, GFS, ECMWF
from wrf_rain import WRF
from rain_model_display import (RAIN_MODELS, complete_totals, forecast_issued_label,
                                high_outlier, hourly_model_rain)


class ModelRainDisplayTests(unittest.TestCase):
    def setUp(self):
        self.first = pd.Timestamp("2026-12-14T00:00:00-03:00")
        self.time = pd.date_range(self.first + pd.Timedelta(hours=1), periods=24, freq="h")
        self.data = pd.DataFrame({
            ICON: [2.0] * 24, GFS: [1.0] * 24, ECMWF: [0.0] * 24, WRF: [1.5] * 24
        }, index=self.time)

    def test_four_separate_sources_in_correct_order(self):
        self.assertEqual(RAIN_MODELS, ((ICON, "ICON"), (GFS, "GFS"), (ECMWF, "ECMWF"), (WRF, "WRF")))
        totals = complete_totals(self.data, self.first, 24)
        self.assertEqual(totals, {ICON: 48.0, GFS: 24.0, ECMWF: 0.0, WRF: 36.0})

    def test_end_of_hour_timestamps_preserved(self):
        rows = hourly_model_rain(self.data, self.first, 24)
        self.assertEqual(rows.index[0], self.first + pd.Timedelta(hours=1))
        self.assertEqual(rows.index[-1], self.first + pd.Timedelta(hours=24))
        self.assertEqual(rows.iloc[0][ICON], 2)

    def test_missing_one_hour_invalidates_only_that_model(self):
        self.data.loc[self.time[7], ICON] = np.nan
        totals = complete_totals(self.data, self.first, 24)
        self.assertIsNone(totals[ICON])
        self.assertEqual(totals[GFS], 24.0)
        self.assertEqual(totals[ECMWF], 0.0)

    def test_partial_day_has_only_future_hours(self):
        totals = complete_totals(self.data, self.first + pd.Timedelta(hours=10), 14)
        self.assertEqual(totals[ICON], 28.0)
        self.assertEqual(totals[GFS], 14.0)
        self.assertEqual(totals[ECMWF], 0.0)

    def test_no_sample_is_not_zero(self):
        missing = pd.DataFrame(index=self.time)
        totals = complete_totals(missing, self.first, 24)
        self.assertEqual(totals, {ICON: None, GFS: None, ECMWF: None, WRF: None})

    def test_genuine_zero_is_displayable(self):
        totals = complete_totals(self.data, self.first, 24)
        self.assertEqual(totals[ECMWF], 0.0)

    def test_invalid_negative_and_extreme_are_missing(self):
        self.data.loc[self.time[3], ICON] = -1
        self.data.loc[self.time[4], GFS] = 300
        totals = complete_totals(self.data, self.first, 24)
        self.assertIsNone(totals[ICON])
        self.assertIsNone(totals[GFS])
        self.assertEqual(totals[ECMWF], 0.0)

    def test_disagreement_highlight_does_not_remove_icon(self):
        totals = {ICON: 88.3, GFS: 41.4, ECMWF: 41.19}
        self.assertEqual(high_outlier(totals), ICON)
        self.assertEqual(totals[ICON], 88.3)

    def test_forecast_issued_label_uses_local_time(self):
        # 23:44 UTC on 20/12 is 20:44 in America/Sao_Paulo.
        record = {"issued_utc": "2026-12-20T23:44:42.296526+00:00"}
        self.assertEqual(forecast_issued_label(record), "Prev. 20/12 20:44")

    def test_forecast_issued_label_never_guesses(self):
        for record in ({}, {"issued_utc": None}, {"issued_utc": "invalid"},
                       {"issued_utc": "2026-12-20T23:44:42"}, None):
            self.assertEqual(forecast_issued_label(record), "")

    def test_disagreement_requires_three_complete_models(self):
        self.assertIsNone(high_outlier({ICON: 88.3, GFS: 41.4, ECMWF: None}))
        self.assertIsNone(high_outlier({ICON: 52.0, GFS: 41.4, ECMWF: 41.19}))


if __name__ == "__main__":
    unittest.main()
