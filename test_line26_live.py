"""Offline tests for the optional Linha 26 WeatherLink parser."""
import unittest
import pandas as pd
from line26_live import parse_current, get_recent_observation, current_temperature

NOW = pd.Timestamp("2026-12-12T23:00:00Z")


def payload(ts, **values):
    return {"sensors": [{"lsid": 123, "data_structure_type": 10, "data": [{"ts": int(pd.Timestamp(ts).timestamp()), **values}]}]}


class Linha26Tests(unittest.TestCase):
    def test_recent_zero_is_a_valid_observation(self):
        result = parse_current(payload("2026-12-12T22:55:00Z",
                                       rainfall_daily_mm=0, rain_rate_last_mm=0), now=NOW)
        self.assertEqual(result["state"], "Recente")
        self.assertEqual(result["rain_today_mm"], 0)
        self.assertEqual(result["rain_rate_mm_h"], 0)

    def test_stale_data_not_zero(self):
        result = parse_current(payload("2026-12-12T21:00:00Z", rainfall_daily_mm=9), now=NOW)
        self.assertNotEqual(result["state"], "Recente")
        self.assertIsNone(result["rain_today_mm"])

    def test_future_data_rejected(self):
        result = parse_current(payload("2026-12-12T23:20:00Z", rainfall_daily_mm=9), now=NOW)
        self.assertIsNone(result["rain_today_mm"])

    def test_broken_payload_safe(self):
        self.assertIsNone(parse_current({"sensors": "invalid"}, now=NOW)["rain_today_mm"])

    def test_inches_converted(self):
        result = parse_current(payload("2026-12-12T22:59:00Z",
                                       rainfall_daily_in=1.0, rain_rate_last_in=0.5), now=NOW)
        self.assertEqual(result["rain_today_mm"], 25.4)
        self.assertEqual(result["rain_rate_mm_h"], 12.7)

    def test_pre_midnight_total_not_shown_as_today(self):
        # 23:30 UTC = 20:30 BRT; now 03:10 UTC = 00:10 next day BRT.
        tomorrow = pd.Timestamp("2026-12-13T03:10:00Z")
        result = parse_current(payload("2026-12-13T02:55:00Z", rainfall_daily_mm=8,
                                       rain_rate_last_mm=1), now=tomorrow)
        self.assertIsNone(result["rain_today_mm"])
        self.assertEqual(result["rain_rate_mm_h"], 1)

    def test_invalid_negative_rain(self):
        result = parse_current(payload("2026-12-12T22:58:00Z",
                                       rainfall_daily_mm=-1, rain_rate_last_mm=-1), now=NOW)
        self.assertIsNone(result["rain_today_mm"])

    def test_no_credentials_skips_network(self):
        self.assertEqual(get_recent_observation()["state"], "Credenciais nao configuradas")


    def test_temperature_from_outdoor_iss_fahrenheit(self):
        ts = int(pd.Timestamp("2026-12-12T22:55:00Z").timestamp())
        response = {"sensors": [{
            "lsid": 456, "data_structure_type": 10,
            "data": [{"ts": ts, "temp": 68.0, "hum": 93}],
        }]}
        parsed = parse_current(response, now=NOW)
        self.assertEqual(parsed["state"], "Recente")
        self.assertEqual(parsed["temperature_c"], 20.0)
        self.assertIsNone(parsed["rain_today_mm"])
        self.assertEqual(current_temperature(parsed, now=NOW)[0], 20.0)

    def test_indoor_temperature_is_never_claimed_as_outdoor(self):
        ts = int(pd.Timestamp("2026-12-12T22:55:00Z").timestamp())
        response = {"sensors": [{
            "lsid": 999, "data_structure_type": 21,
            "data": [{"ts": ts, "temp": 75.0}],
        }]}
        parsed = parse_current(response, now=NOW)
        self.assertIsNone(parsed["temperature_c"])
        self.assertIsNone(current_temperature(parsed, now=NOW)[0])

    def test_legacy_outdoor_temperature_converted(self):
        ts = int(pd.Timestamp("2026-12-12T22:55:00Z").timestamp())
        response = {"sensors": [{
            "lsid": 111, "data_structure_type": 2,
            "data": [{"ts": ts, "temp_out": 77.0, "temp_in": 99.0}],
        }]}
        self.assertEqual(parse_current(response, now=NOW)["temperature_c"], 25.0)

    def test_current_temperature_expires_even_with_cached_response(self):
        ts = int(pd.Timestamp("2026-12-12T22:55:00Z").timestamp())
        response = {"sensors": [{
            "lsid": 456, "data_structure_type": 10,
            "data": [{"ts": ts, "temp": 68.0}],
        }]}
        parsed = parse_current(response, now=NOW)
        after = NOW + pd.Timedelta(minutes=35)
        self.assertIsNone(current_temperature(parsed, now=after)[0])

    def test_temperature_and_rain_keep_independent_timestamps(self):
        temp_ts = int(pd.Timestamp("2026-12-12T22:59:00Z").timestamp())
        rain_ts = int(pd.Timestamp("2026-12-12T22:45:00Z").timestamp())
        response = {"sensors": [
            {"lsid": 321, "data_structure_type": 10,
             "data": [{"ts": temp_ts, "temp": 70.0}]},
            {"lsid": 789, "data_structure_type": 10,
             "data": [{"ts": rain_ts, "rainfall_daily_mm": 0.0}]},
        ]}
        parsed = parse_current(response, now=NOW)
        self.assertAlmostEqual(parsed["temperature_c"], 21.1, places=1)
        self.assertEqual(parsed["rain_today_mm"], 0.0)
        self.assertNotEqual(parsed["observed_utc"], parsed["temperature_observed_utc"])

    def test_invalid_temperature_value_is_unavailable(self):
        ts = int(pd.Timestamp("2026-12-12T22:59:00Z").timestamp())
        response = {"sensors": [{
            "lsid": 456, "data_structure_type": 10,
            "data": [{"ts": ts, "temp": 250}],
        }]}
        self.assertIsNone(parse_current(response, now=NOW)["temperature_c"])

    def test_missing_credentials_produce_no_temperature(self):
        response = get_recent_observation()
        self.assertIsNone(response["temperature_c"])
        self.assertIsNone(current_temperature(response, now=NOW)[0])



class StreamlitImportCompatibilityTests(unittest.TestCase):
    """Verify app.py tolerates an already-cached older WeatherLink module."""

    def _load_app_import_block(self, module):
        import ast
        import sys
        import types
        from pathlib import Path
        from unittest.mock import patch
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        position = next(i for i, node in enumerate(tree.body)
                        if isinstance(node, ast.ImportFrom) and node.module == "line26_live")
        optional = next(node for node in tree.body[position + 1:] if isinstance(node, ast.Try) and any(isinstance(child, ast.ImportFrom) and child.module == "line26_live" for child in node.body))
        code = compile(ast.Module(body=[tree.body[position], optional], type_ignores=[]),
                       "app.py", "exec")
        fake = types.ModuleType("line26_live")
        fake.get_recent_observation = lambda *args, **kwargs: {"state": "Sem leitura"}
        if module == "new":
            fake.current_temperature = lambda observation, now=None: (20.5, "2026-12-13T12:00:00+00:00")
        namespace = {}
        with patch.dict(sys.modules, {"line26_live": fake}):
            exec(code, namespace)
        return namespace

    def test_missing_optional_temperature_helper_never_crashes(self):
        namespace = self._load_app_import_block("old")
        self.assertEqual(namespace["get_recent_observation"]()["state"], "Sem leitura")
        self.assertEqual(namespace["current_temperature"]({}, now=None), (None, None))

    def test_current_temperature_used_when_available(self):
        namespace = self._load_app_import_block("new")
        self.assertEqual(namespace["current_temperature"]({}, now=None)[0], 20.5)


if __name__ == "__main__":
    unittest.main()
