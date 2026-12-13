"""Offline tests for station-specific regional context and freshness."""
import unittest
import pandas as pd

from regional_rain_context import regional_references

NOW = pd.Timestamp("2026-12-12T23:00:00Z")


def report(panambi=None, ijui=None):
    rows = []
    for code, row in (("DCRS-00023", panambi), ("DCRS-00130", ijui)):
        if row is not None:
            rows.append({"code": code, **row})
    return {"state": "Consulta realizada", "stations": rows}


def station(time="2026-12-12T19:50:00-03:00",
            rain=0.0, state="Recente e homologada"):
    return {"observed_local": time, "rain_1h_mm": rain,
            "rain_3h_mm": 0.4, "state": state, "distance_km": 18.9}


class RegionalContextTests(unittest.TestCase):
    def test_valid_zero_is_not_missing(self):
        rows = regional_references(report(panambi=station()), now=NOW)
        self.assertEqual(rows[0]["rain_1h_mm"], 0.0)
        self.assertEqual(rows[0]["rain_status"], "Sem chuva medida")

    def test_other_city_is_never_filled_in(self):
        rows = regional_references(report(panambi=station(rain=3.0)), now=NOW)
        self.assertEqual(rows[0]["rain_1h_mm"], 3.0)
        self.assertIsNone(rows[1]["rain_1h_mm"])

    def test_stale_cache_data_rejected_at_render_time(self):
        rows = regional_references(report(panambi=station()), now=NOW + pd.Timedelta(hours=1))
        self.assertIsNone(rows[0]["rain_1h_mm"])

    def test_unhomologated_data_rejected(self):
        rows = regional_references(report(ijui=station(state="Chuva não homologada", rain=5.0)), now=NOW)
        self.assertIsNone(rows[1]["rain_1h_mm"])

    def test_missing_timestamp_rejected(self):
        rows = regional_references(report(panambi=station(time=None)), now=NOW)
        self.assertIsNone(rows[0]["rain_1h_mm"])

    def test_future_timestamp_rejected(self):
        rows = regional_references(report(ijui=station(time="2026-12-12T21:00:00-03:00")), now=NOW)
        self.assertIsNone(rows[1]["rain_1h_mm"])

    def test_no_stations(self):
        rows = regional_references({"stations": []}, now=NOW)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(not r["valid"] for r in rows))


if __name__ == "__main__":
    unittest.main()
