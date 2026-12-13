"""Offline tests for the optional Linha 26 WeatherLink parser."""
import unittest
import pandas as pd
from line26_live import parse_current, get_recent_observation

NOW = pd.Timestamp("2026-12-12T23:00:00Z")


def payload(ts, **values):
    return {"sensors": [{"lsid": 123, "data": [{"ts": int(pd.Timestamp(ts).timestamp()), **values}]}]}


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


if __name__ == "__main__":
    unittest.main()
