"""The production policy is ICON + GFS + ECMWF, never the previous seven models."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import operational as o
from engine import VARIABLES


class ThreeModelOperationalTests(unittest.TestCase):
    def setUp(self):
        self.now = pd.Timestamp("2026-12-12T00:00:00Z")
        self.hours = pd.date_range(self.now, periods=193, freq="h", name="time")
        self.values = {o.ICON: 10.0, o.GFS: 20.0, o.ECMWF: 30.0}
        self.data = {
            name: pd.DataFrame(
                {v: val for v in VARIABLES}, index=self.hours
            ) for name, val in self.values.items()
        }

    def test_exact_three_sources(self):
        self.assertEqual(set(o.MODELS), {o.ICON, o.GFS, o.ECMWF})
        self.assertEqual(set(o.BASE_MODELS), set(o.MODELS))
        self.assertEqual(o.POLICY_VERSION, "v5-icon-gfs-ecmwf")

    def test_three_way_mean_for_all_variables(self):
        out, matrix = o.forecast(self.data, now=self.now)
        for variable in VARIABLES:
            row = out[variable].loc[self.hours[24]]
            self.assertEqual(row["consensus"], 20.0)
            self.assertEqual(row["minimum"], 10.0)
            self.assertEqual(row["maximum"], 30.0)
            self.assertEqual(row["models"], 3)
            self.assertEqual(row["families"], 3)
            self.assertEqual(row["status"], "Média de ICON, GFS e ECMWF")
            self.assertTrue(pd.isna(row["rain_probability"]))
            self.assertEqual(row["specialist"], "")
            self.assertEqual(set(matrix[variable]), set(o.MODELS))

    def test_missing_model_is_not_a_fake_zero(self):
        self.data[o.ECMWF].loc[self.hours[24], "precipitation"] = np.nan
        out, _ = o.forecast(self.data, now=self.now)
        row = out["precipitation"].loc[self.hours[24]]
        self.assertEqual(row["consensus"], 15.0)
        self.assertEqual(row["models"], 2)
        self.assertEqual(row["status"], "Dados parciais - menos de 3 modelos")

    def test_missing_all_values_stays_missing(self):
        for model in self.data.values():
            model.loc[self.hours[24], "precipitation"] = np.nan
        out, _ = o.forecast(self.data, now=self.now)
        row = out["precipitation"].loc[self.hours[24]]
        self.assertTrue(pd.isna(row["consensus"]))
        self.assertEqual(row["models"], 0)
        self.assertEqual(row["status"], "Sem dados meteorológicos disponíveis")

    def test_old_calibration_never_changes_prediction(self):
        legacy = {"groups": {
            "1:precipitation": {
                "models": [o.ICON, o.GFS],
                "weights": {o.ICON: 0.99, o.GFS: 0.01},
                "corrections": {o.ICON: 100, o.GFS: 100},
                "approved_for_operation": True
            }
        }}
        baseline, _ = o.forecast(self.data, now=self.now)
        calibrated, _ = o.forecast(self.data, calibration=legacy, now=self.now)
        for name in VARIABLES:
            pd.testing.assert_frame_equal(baseline[name], calibrated[name])

    def test_only_three_collected(self):
        with patch.object(o, "fetch_model", side_effect=lambda m: (self.data[m], [])) as mocked:
            data, errors = o.collect_operational_models()
        self.assertEqual(set(data), set(o.MODELS))
        self.assertEqual(mocked.call_count, 3)
        self.assertEqual(errors, {})

    def test_missing_one_collection_does_not_halt(self):
        def fetch(m):
            if m == o.ECMWF:
                raise RuntimeError("temporarily unavailable")
            return self.data[m], []
        with patch.object(o, "fetch_model", side_effect=fetch):
            data, errors = o.collect_operational_models()
        self.assertEqual(set(data), {o.ICON, o.GFS})
        self.assertIn(o.ECMWF, errors)

    def test_no_specialist_from_previous_policy(self):
        out, _ = o.forecast(self.data, now=self.now)
        self.assertEqual(o.specialist_usage(out), {})

    def test_rejects_out_of_range_values(self):
        self.data[o.ICON].loc[self.hours[24], "precipitation"] = -5
        self.data[o.ECMWF].loc[self.hours[24], "precipitation"] = 500
        out, _ = o.forecast(self.data, now=self.now)
        self.assertEqual(out["precipitation"].loc[self.hours[24], "consensus"], 20)
        self.assertEqual(out["precipitation"].loc[self.hours[24], "models"], 1)


if __name__ == "__main__":
    unittest.main()
