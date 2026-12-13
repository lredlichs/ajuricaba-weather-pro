"""No private Windy alert claims: pure experimental forecast signal tests."""
import unittest

from forecast_attention import evaluate_attention


class AttentionTests(unittest.TestCase):
    def test_signal_for_six_hour_accumulation(self):
        rain = [3.0] * 6 + [0.0] * 18
        data = evaluate_attention(rain, [10.0] * 24, 0.1)
        self.assertIn("chuva_6h", [item["type"] for item in data["signals"]])

    def test_daily_rain_requires_24_hour_coverage(self):
        rain = [2.0] * 23 + [None]
        data = evaluate_attention(rain, [None] * 24, 0.1)
        self.assertNotIn("chuva_24h", [item["type"] for item in data["signals"]])

    def test_gust_signal(self):
        data = evaluate_attention([0.0] * 24, [65.0] + [0.0] * 23, 0.0)
        self.assertIn("rajada", [item["type"] for item in data["signals"]])

    def test_stale_data_produces_no_alerts(self):
        data = evaluate_attention([50.0] * 24, [100.0] * 24, 12)
        self.assertEqual(data["status"], "desatualizada")
        self.assertFalse(data["signals"])

    def test_missing_data_not_automatically_safe(self):
        data = evaluate_attention([None] * 24, [None] * 24, 0)
        self.assertEqual(data["status"], "dados_insuficientes")

    def test_no_threshold_not_official_all_clear(self):
        data = evaluate_attention([0.0] * 24, [0.0] * 24, 0)
        self.assertEqual(data["status"], "sem_limite_atingido")
        self.assertEqual(data["signals"], [])


if __name__ == "__main__":
    unittest.main()
