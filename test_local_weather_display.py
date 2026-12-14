"""Safety checks for public Linha 26 and Ajuricaba-source presentation."""
import unittest

import pandas as pd

from line26_public import STATION_UUID, parse_page
from local_weather_display import local_observations

NOW = pd.Timestamp("2026-12-13T23:00:00Z")
CARD = """<article>
Ajuricaba/RS SIMAGRORS064-FETAG-LINHA 26 🌩️
23.7°C 19.9°C 23.7°C Chuva intensa 6.4 km/h
🧭 1006.9 hPa Chuva 🌧️ 34.6 mm/dia 96.6 mm/mês | 2264.8 mm/ano
Umidade 💧 85% 84% / 95% Pto. Orvalho 21.0°C
Elevação 🗻 0 m Weatherlink | 13/12 às 17:53
2fd50acd-d02b-4b69-9214-0fa4de00f703
</article>"""


class PublicPageTests(unittest.TestCase):
    def test_realistic_html_station(self):
        result = parse_page(CARD, now=NOW)
        self.assertEqual(result["station_uuid"], STATION_UUID)
        self.assertEqual(result["state"], "Leitura de hoje")
        self.assertEqual(result["rain_today_mm"], 34.6)
        self.assertEqual(result["temperature_c"], 23.7)
        self.assertEqual(result["observed_local"][:16], "2026-12-13T17:53")

    def test_stale_today_rain_is_kept_but_temperature_hidden(self):
        result = parse_page(CARD.replace("17:53", "15:00"), now=NOW)
        self.assertEqual(result["state"], "Leitura de hoje atrasada")
        self.assertEqual(result["rain_today_mm"], 34.6)
        self.assertIsNone(result["temperature_c"])

    def test_fresh_temperature_and_humidity(self):
        result = parse_page(CARD.replace("17:53", "19:55"), now=NOW)
        self.assertEqual(result["rain_today_mm"], 34.6)
        self.assertEqual(result["temperature_c"], 23.7)
        self.assertEqual(result["relative_humidity_pct"], 85)

    def test_unrelated_city_not_claimed(self):
        foreign = CARD.replace("Ajuricaba/RS", "Ijuí/RS")
        result = parse_page(foreign, now=NOW)
        self.assertIsNone(result["rain_today_mm"])

    def test_unrelated_uuid_not_claimed(self):
        result = parse_page(CARD.replace(STATION_UUID, "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"), now=NOW)
        self.assertIsNone(result["rain_today_mm"])

    def test_previous_day_not_today(self):
        result = parse_page(CARD.replace("13/12", "12/12"), now=NOW)
        self.assertIsNone(result["rain_today_mm"])

    def test_no_hourly_data_from_website(self):
        result = parse_page(CARD, now=NOW)
        self.assertNotIn("rain_hour_mm", result)

    def test_zero_rain_from_verified_station(self):
        result = parse_page(CARD.replace("34.6 mm/dia", "0 mm/dia"), now=NOW)
        self.assertEqual(result["rain_today_mm"], 0.0)


class IndependentSourcesTests(unittest.TestCase):
    def test_public_line26_data_does_not_change_inmet(self):
        public = parse_page(CARD, now=NOW)
        result = local_observations({}, public, {
            "station": "B843", "last_observed_utc": "2026-11-30T23:00:00Z",
            "latest": {"temperature_2m": 27.4}, "today_rain": {
                "date": "2026-12-13", "mm": None,
            },
        }, now=NOW)
        self.assertEqual(result[0]["rain_today_mm"], 34.6)
        self.assertIsNone(result[1]["rain_today_mm"])
        self.assertIsNone(result[1]["temperature_c"])

    def test_direct_recent_weatherlink_is_preferred(self):
        direct = {
            "station_uuid": STATION_UUID, "observed_utc": "2026-12-13T22:55:00Z",
            "rain_today_mm": 40.1, "temperature_c": 25,
            "temperature_observed_utc": "2026-12-13T22:55:00Z",
        }
        rows = local_observations(direct, parse_page(CARD, now=NOW), {}, now=NOW)
        self.assertEqual(rows[0]["rain_today_mm"], 40.1)
        self.assertEqual(rows[0]["temperature_c"], 25)

    def test_inmet_station_identity_required(self):
        wrong = {
            "station": "B844", "last_observed_utc": "2026-12-13T22:55:00Z",
            "latest": {"temperature_2m": 25}, "today_rain": {
                "date": "2026-12-13", "mm": 15,
                "valid_hours": 12, "expected_hours": 12,
                "through_utc": "2026-12-13T22:00:00Z",
            },
        }
        rows = local_observations({}, {}, wrong, now=NOW)
        self.assertIsNone(rows[1]["rain_today_mm"])
        self.assertIsNone(rows[1]["temperature_c"])

    def test_inmet_complete_daily_accumulation_only(self):
        data = {
            "station": "B843", "last_observed_utc": "2026-12-13T22:55:00Z",
            "latest": {"temperature_2m": 25.0, "relative_humidity_2m": 89.0},
            "today_rain": {
                "date": "2026-12-13", "mm": 18.2,
                "valid_hours": 15, "expected_hours": 15,
                "through_utc": "2026-12-13T22:00:00Z",
            },
        }
        rows = local_observations({}, {}, data, now=NOW)
        self.assertEqual(rows[1]["rain_today_mm"], 18.2)
        self.assertEqual(rows[1]["temperature_c"], 25.0)
        data["today_rain"]["valid_hours"] = 14
        rows = local_observations({}, {}, data, now=NOW)
        self.assertIsNone(rows[1]["rain_today_mm"])


if __name__ == "__main__":
    unittest.main()
