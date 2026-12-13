"""Offline tests for the Defesa Civil RS rain parser near Ajuricaba."""
import unittest

import pandas as pd

from defesa_rs_live import distance_km, parse_nearby

NOW = pd.Timestamp("2026-12-12T23:00:00Z")


def sample(
    timestamp="2026-12-12T19:55:00",
    latitude=-28.2208,
    longitude=-53.6736,
    homologated=True,
    rain="2.5",
    maintenance=False,
):
    # The station timestamp is Brazilian local time without an offset.
    return {
        "codigo": "TEST1",
        "name": {"general": "Ajuricaba", "local": "Teste"},
        "timestamp": timestamp,
        "position": {"latitude": latitude, "longitude": longitude},
        "data": {
            "chuva": {
                "homologacao": {"relacao": {"valido": {"value": homologated}}},
                "acumulado": {
                    "h001": {"value": rain},
                    "min005": {"value": "0.0"},
                },
            },
        },
        "resource": {
            "estacao": {"estado": {"manutencao": {"value": maintenance}}},
        },
    }


def wrap(*stations):
    return {"data": {"tags_data": {"qualle_meteorologia": list(stations)}}}


class DefesaRSReaderTests(unittest.TestCase):
    def test_distance(self):
        self.assertAlmostEqual(
            distance_km(-28.2208, -53.6736, -28.2208, -53.6736), 0,
        )

    def test_recent_measured_zero(self):
        result = parse_nearby(wrap(sample(rain="0")), now=NOW)
        self.assertEqual(result["stations"][0]["rain_1h_mm"], 0)
        self.assertEqual(result["stations"][0]["state"], "Recente e homologada")

    def test_stale_data_not_zero(self):
        result = parse_nearby(
            wrap(sample(timestamp="2026-12-12T17:00:00")), now=NOW,
        )
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])
        self.assertEqual(result["stations"][0]["state"], "Atrasada ou sem horário")

    def test_unhomologated_reading_hidden(self):
        result = parse_nearby(wrap(sample(homologated=False)), now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])

    def test_maintenance_reading_hidden(self):
        result = parse_nearby(wrap(sample(maintenance=True)), now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])

    def test_missing_response_is_not_no_rain(self):
        result = parse_nearby({}, now=NOW)
        self.assertNotEqual(result["state"], "Consulta realizada")
        self.assertEqual(result["stations"], [])

    def test_far_station_excluded(self):
        result = parse_nearby(
            wrap(sample(latitude=-30.0, longitude=-51.0)), now=NOW,
        )
        self.assertEqual(result["station_count"], 0)

    def test_invalid_rain_not_zero(self):
        result = parse_nearby(wrap(sample(rain="-1")), now=NOW)
        self.assertIsNone(result["stations"][0]["rain_1h_mm"])


if __name__ == "__main__":
    unittest.main()
