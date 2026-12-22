"""Safety checks for public Linha 26 and Ajuricaba-source presentation."""
import unittest

import pandas as pd

from line26_public import STATION_UUID, parse_page
from local_weather_display import local_observations, measurement_status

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

    def test_month_year_counters_from_identified_station(self):
        result = parse_page(CARD, now=NOW)
        self.assertEqual(result["rain_month_mm"], 96.6)
        self.assertEqual(result["rain_year_mm"], 2264.8)
        bad = parse_page(CARD.replace("96.6 mm/mês","1.0 mm/mês"), now=NOW)
        self.assertIsNone(bad["rain_month_mm"])
        self.assertIsNone(bad["rain_year_mm"])
        self.assertEqual(bad["rain_today_mm"], 34.6)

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


class Linha26OnlyTests(unittest.TestCase):
    def test_only_local_line26_shown(self):
        public = parse_page(CARD, now=NOW)
        rows = local_observations({}, public, now=NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "SIMAGRORS064")
        self.assertEqual(rows[0]["rain_today_mm"], 34.6)

    def test_direct_weatherlink_wins(self):
        direct = {"station_uuid": STATION_UUID,
                  "observed_utc": "2026-12-13T22:55:00Z",
                  "rain_today_mm": 40.1,
                  "temperature_c": 25,
                  "temperature_observed_utc": "2026-12-13T22:55:00Z"}
        rows = local_observations(direct, parse_page(CARD, now=NOW), now=NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rain_today_mm"], 40.1)

    def test_measurement_age_boundaries(self):
        for seconds, label in [(0, "Atualizada"), (900, "Atualizada"),
                               (901, "Atrasada"), (1800, "Atrasada"),
                               (1801, "Desatualizada")]:
            stamp = NOW - pd.Timedelta(seconds=seconds)
            self.assertEqual(measurement_status(stamp, NOW)[1], label)
        self.assertEqual(measurement_status(NOW, NOW)[2], "20:00")
        self.assertEqual(measurement_status(NOW - pd.Timedelta(days=1), NOW)[2], "12/12 20:00")
        for stamp in (None, "invalid", NOW + pd.Timedelta(seconds=1)):
            self.assertEqual(measurement_status(stamp, NOW)[1:], ("Sem medição", "—"))

    def test_wrong_station_ignored(self):
        rows = local_observations({"station_uuid": "wrong",
                                    "rain_today_mm": 100}, {}, now=NOW)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["rain_today_mm"])


if __name__ == "__main__":
    unittest.main()
